from __future__ import annotations

import re
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .records import Chunk, VerifiedClaim, VerifiedResponse


class CitationVerifier:
    """Verifies that generated claims are grounded in retrieved context.

    Algorithm:
    1. Split the generated response into individual claims (sentences)
    2. For each claim, find the most similar chunk in the retrieved context
    3. If similarity >= threshold (0.7), the claim is grounded -> attach citation
    4. If similarity < threshold, the claim is ungrounded -> flag as hallucination

    Why this matters: an LLM can generate a perfectly fluent response that
    contradicts the retrieved documents. Without verification, users trust
    hallucinated claims because they are presented alongside real citations.

    The threshold of 0.7 is calibrated empirically:
    - Below 0.6: too many false positives (unrelated content marked as grounded)
    - Above 0.8: too many false negatives (paraphrased content marked as hallucinated)
    - 0.7 balances precision and recall for most document types

    For high-stakes domains (legal, medical), raise the threshold to 0.8 and
    require human review for any claim below 0.85.
    """

    # Sentence boundary pattern for splitting responses into claims
    CLAIM_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

    def __init__(
        self,
        embedder: SentenceTransformer,
        grounding_threshold: float = 0.7,
    ) -> None:
        self.embedder = embedder
        self.grounding_threshold = grounding_threshold

    def verify(self, response: str, context_chunks: list[Chunk]) -> VerifiedResponse:
        """Verify each claim in the response against the retrieved context."""
        claims = self._split_into_claims(response)

        if not claims or not context_chunks:
            return VerifiedResponse(
                claims=[],
                grounding_ratio=0.0,
                flagged_hallucinations=[],
            )

        # Encode all claims and context chunks in batch
        claim_embeddings = self.embedder.encode(claims, show_progress_bar=False)
        context_texts = [c.content for c in context_chunks]
        context_embeddings = self.embedder.encode(context_texts, show_progress_bar=False)

        verified_claims = []
        for claim_text, claim_emb in zip(claims, claim_embeddings):
            # Find the most similar context chunk
            best_similarity = 0.0
            best_chunk_idx = 0

            for j, ctx_emb in enumerate(context_embeddings):
                sim = self._cosine_similarity(claim_emb, ctx_emb)
                if sim > best_similarity:
                    best_similarity = sim
                    best_chunk_idx = j

            best_chunk = context_chunks[best_chunk_idx]
            grounded = best_similarity >= self.grounding_threshold

            verified_claims.append(
                VerifiedClaim(
                    text=claim_text,
                    grounded=grounded,
                    citation_source=best_chunk.metadata.get("source_document_id")
                    if grounded
                    else None,
                    citation_chunk_id=best_chunk.chunk_id if grounded else None,
                    confidence=best_similarity,
                )
            )

        grounded_count = sum(1 for c in verified_claims if c.grounded)
        total = len(verified_claims)
        grounding_ratio = grounded_count / total if total > 0 else 0.0
        ungrounded = [c for c in verified_claims if not c.grounded]

        return VerifiedResponse(
            claims=verified_claims,
            grounding_ratio=grounding_ratio,
            flagged_hallucinations=ungrounded,
        )

    def _split_into_claims(self, text: str) -> list[str]:
        """Split response text into individual claims (sentences)."""
        text = text.strip()
        if not text:
            return []

        claims = self.CLAIM_SPLIT_RE.split(text)
        # Filter out very short fragments (e.g., "Yes." or "No.")
        return [c.strip() for c in claims if len(c.strip()) > 20]

    @staticmethod
    def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        """Compute cosine similarity between two vectors."""
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

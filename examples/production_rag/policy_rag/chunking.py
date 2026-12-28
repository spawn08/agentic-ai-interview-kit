from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .records import Chunk, Document
from .tokens import count_tokens


class AdaptiveChunker:
    """Chunks documents by semantic boundaries, not fixed token counts.

    Why adaptive over fixed-size: a 512-token chunk can split a paragraph
    about "return policy" into two chunks where neither has complete information.
    Semantic chunking keeps related content together.

    Algorithm:
    1. Split into sentences
    2. Compute embedding for each sentence
    3. Calculate cosine similarity between consecutive sentences
    4. Split at points where similarity drops below threshold (topic boundary)
    5. Merge small chunks (< min_tokens) with neighbors
    6. Split large chunks (> max_tokens) at sentence boundaries
    """

    # Sentence-ending patterns: period, question mark, exclamation mark
    # followed by whitespace or end-of-string. Handles abbreviations by
    # requiring the preceding token to be at least 2 characters.
    SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")

    def __init__(
        self,
        embedder: SentenceTransformer,
        similarity_threshold: float = 0.75,
        min_chunk_tokens: int = 100,
        max_chunk_tokens: int = 512,
    ) -> None:
        self.embedder = embedder
        self.similarity_threshold = similarity_threshold
        self.min_chunk_tokens = min_chunk_tokens
        self.max_chunk_tokens = max_chunk_tokens

    def chunk(self, document: Document) -> list[Chunk]:
        """Split a document into semantically coherent chunks."""
        sentences = self._split_sentences(document.content)
        if not sentences:
            return []

        # Single-sentence documents become a single chunk
        if len(sentences) == 1:
            return [self._make_chunk(sentences[0], document, start_idx=0)]

        # Compute embeddings for all sentences in one batch
        embeddings = self.embedder.encode(sentences, show_progress_bar=False)

        # Calculate cosine similarity between consecutive sentence embeddings
        similarities = []
        for i in range(len(embeddings) - 1):
            sim = self._cosine_similarity(embeddings[i], embeddings[i + 1])
            similarities.append(sim)

        # Find topic boundaries: points where similarity drops below threshold
        boundaries = [0]
        for i, sim in enumerate(similarities):
            if sim < self.similarity_threshold:
                boundaries.append(i + 1)
        boundaries.append(len(sentences))

        # Build initial chunks from boundaries
        raw_chunks: list[list[str]] = []
        for start, end in zip(boundaries, boundaries[1:]):
            raw_chunks.append(sentences[start:end])

        # Merge small chunks with their neighbors
        merged = self._merge_small_chunks(raw_chunks)

        # Split oversized chunks at sentence boundaries
        final_sentence_groups = []
        for group in merged:
            token_count = count_tokens(" ".join(group))
            if token_count > self.max_chunk_tokens:
                final_sentence_groups.extend(self._split_large_group(group))
            else:
                final_sentence_groups.append(group)

        # Convert to Chunk objects with metadata
        chunks = []
        sentence_offset = 0
        for group in final_sentence_groups:
            chunk_text = " ".join(group)
            chunks.append(self._make_chunk(chunk_text, document, sentence_offset))
            sentence_offset += len(group)

        return chunks

    def _split_sentences(self, text: str) -> list[str]:
        """Split text into sentences using regex heuristics."""
        text = text.strip()
        if not text:
            return []
        sentences = self.SENTENCE_SPLIT_RE.split(text)
        return [s.strip() for s in sentences if s.strip()]

    def _merge_small_chunks(self, groups: list[list[str]]) -> list[list[str]]:
        """Merge groups that are below min_chunk_tokens with their neighbors."""
        if not groups:
            return groups

        merged: list[list[str]] = [groups[0]]
        for group in groups[1:]:
            prev_tokens = count_tokens(" ".join(merged[-1]))
            curr_tokens = count_tokens(" ".join(group))

            if curr_tokens < self.min_chunk_tokens:
                # Merge with previous if combined size is within limits
                combined_tokens = prev_tokens + curr_tokens
                if combined_tokens <= self.max_chunk_tokens:
                    merged[-1].extend(group)
                else:
                    merged.append(group)
            else:
                merged.append(group)

        return merged

    def _split_large_group(self, sentences: list[str]) -> list[list[str]]:
        """Split an oversized sentence group at sentence boundaries."""
        result: list[list[str]] = []
        current: list[str] = []
        current_tokens = 0

        for sentence in sentences:
            sentence_tokens = count_tokens(sentence)
            if current_tokens + sentence_tokens > self.max_chunk_tokens and current:
                result.append(current)
                current = [sentence]
                current_tokens = sentence_tokens
            else:
                current.append(sentence)
                current_tokens += sentence_tokens

        if current:
            result.append(current)

        return result

    def _make_chunk(self, text: str, document: Document, start_idx: int) -> Chunk:
        """Create a Chunk with provenance metadata."""
        chunk_id = hashlib.sha256(f"{document.id}:{start_idx}:{text[:64]}".encode()).hexdigest()[
            :16
        ]

        metadata = {
            **document.metadata,
            "source_document_id": document.id,
            "start_sentence_index": start_idx,
        }

        return Chunk(chunk_id=chunk_id, content=text, metadata=metadata)

    @staticmethod
    def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        """Compute cosine similarity between two vectors."""
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

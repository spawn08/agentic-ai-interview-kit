from __future__ import annotations

from .config import CROSS_ENCODER_MODEL
from .records import ScoredChunk


class CrossEncoderReranker:
    """Reranks top-K candidates using a cross-encoder model.

    Why rerank after retrieval (two-stage):
    Cross-encoders score (query, document) pairs jointly -- much more accurate
    than comparing independent embeddings. But they are O(n) per query
    (cannot pre-compute document representations), so running them over
    100K documents is infeasible.

    Solution: retrieve 50 candidates with fast bi-encoder, rerank top 50
    with slow cross-encoder, return top 10.

    Model: the cross-encoder in AGENT_RERANKER_MODEL
    - ~50ms per (query, document) pair on CPU
    - At 50 candidates: ~2.5 seconds total
    - Acceptable for most interactive applications
    - For latency-critical paths, consider distilled models or GPU inference

    Score interpretation: cross-encoder scores are logits, not probabilities.
    Higher is more relevant. The absolute values vary by model, so use them
    only for ranking within a single query, not across queries.
    """

    def __init__(
        self,
        model_name: str = CROSS_ENCODER_MODEL,
        batch_size: int = 16,
    ) -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name)
        self.batch_size = batch_size

    def rerank(
        self,
        query: str,
        candidates: list[ScoredChunk],
        top_k: int = 10,
    ) -> list[ScoredChunk]:
        """Rerank candidates by cross-encoder relevance score.

        Args:
            query: The original user query.
            candidates: Chunks retrieved by the hybrid retriever.
            top_k: Number of top results to return after reranking.

        Returns:
            The top_k candidates sorted by cross-encoder score descending.
        """
        if not candidates:
            return []

        # Build (query, document) pairs for the cross-encoder
        pairs = [(query, c.chunk.content) for c in candidates]

        # Score all pairs in batches
        scores = self.model.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )

        # Attach scores and sort
        for candidate, score in zip(candidates, scores):
            candidate.rerank_score = float(score)

        candidates.sort(key=lambda c: c.rerank_score, reverse=True)
        return candidates[:top_k]

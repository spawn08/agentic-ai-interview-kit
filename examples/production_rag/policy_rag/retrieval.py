from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .indexes import BM25Index, VectorStore
from .records import ScoredChunk


class HybridRetriever:
    """Combines BM25 (lexical) and semantic (embedding) search with reciprocal rank fusion.

    Why hybrid:
    - BM25 excels at exact keyword matches ("error code E-1234")
    - Semantic search excels at conceptual matches ("how to fix login issues")
    - Neither alone covers both. Hybrid catches both.

    Why reciprocal rank fusion (RRF) over linear combination of scores:
    BM25 scores and cosine similarity scores are on completely different scales.
    BM25 might return scores in the range [0, 25] while cosine similarity is
    in [0, 1]. Normalizing them (min-max or z-score) introduces bias because
    the score distributions have different shapes. RRF uses RANKS, not scores,
    which are naturally comparable regardless of the underlying scoring function.

    RRF formula: score(d) = SUM( 1 / (k + rank_i(d)) ) for each retriever i
    where k=60 is a constant that prevents top-ranked documents from
    dominating excessively. The value 60 comes from the original RRF paper
    (Cormack et al., 2009) and works well across diverse retrieval tasks.
    """

    def __init__(
        self,
        bm25_index: BM25Index,
        vector_store: VectorStore,
        embedder: SentenceTransformer,
        rrf_k: int = 60,
    ) -> None:
        self.bm25 = bm25_index
        self.vector_store = vector_store
        self.embedder = embedder
        self.rrf_k = rrf_k

    def retrieve(self, query: str, top_k: int = 20) -> list[ScoredChunk]:
        """Retrieve and fuse results from BM25 and semantic search."""
        # Retrieve from both sources with a wider net
        bm25_results = self.bm25.search(query, top_k=top_k * 2)

        query_embedding = self.embedder.encode(query, show_progress_bar=False)
        semantic_results = self.vector_store.query(query_embedding, top_k=top_k * 2)

        # Build rank maps
        bm25_ranks: dict[str, int] = {}
        for rank, (chunk_id, _score) in enumerate(bm25_results):
            bm25_ranks[chunk_id] = rank + 1  # 1-indexed

        semantic_ranks: dict[str, int] = {}
        for rank, (chunk_id, _score) in enumerate(semantic_results):
            semantic_ranks[chunk_id] = rank + 1

        # Compute RRF scores
        all_chunk_ids = set(bm25_ranks.keys()) | set(semantic_ranks.keys())
        rrf_scores: dict[str, float] = {}

        for chunk_id in all_chunk_ids:
            score = 0.0
            if chunk_id in bm25_ranks:
                score += 1.0 / (self.rrf_k + bm25_ranks[chunk_id])
            if chunk_id in semantic_ranks:
                score += 1.0 / (self.rrf_k + semantic_ranks[chunk_id])
            rrf_scores[chunk_id] = score

        # Sort by fused score and take top_k
        sorted_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[
            :top_k
        ]

        # Hydrate chunks from the vector store
        chunk_map = self.vector_store.get_chunks_by_ids(sorted_ids)

        results = []
        for chunk_id in sorted_ids:
            chunk = chunk_map.get(chunk_id)
            if chunk is None:
                continue

            results.append(
                ScoredChunk(
                    chunk=chunk,
                    bm25_rank=bm25_ranks.get(chunk_id),
                    semantic_rank=semantic_ranks.get(chunk_id),
                    rrf_score=rrf_scores[chunk_id],
                )
            )

        return results

from __future__ import annotations

from typing import Optional

import numpy as np
from rank_bm25 import BM25Okapi

from .records import Chunk


class BM25Index:
    """BM25 Okapi index over chunked documents.

    BM25 is a bag-of-words retrieval function that ranks documents by
    term frequency, inverse document frequency, and document length.
    It has no understanding of semantics but is unbeatable for exact
    keyword and entity matches.
    """

    def __init__(self) -> None:
        self._corpus: list[list[str]] = []
        self._chunk_ids: list[str] = []
        self._index: Optional[BM25Okapi] = None

    def build(self, chunks: list[Chunk]) -> None:
        """Build the BM25 index from a list of chunks."""
        self._corpus = [self._tokenize(c.content) for c in chunks]
        self._chunk_ids = [c.chunk_id for c in chunks]
        self._index = BM25Okapi(self._corpus)

    def search(self, query: str, top_k: int = 40) -> list[tuple[str, float]]:
        """Return top_k (chunk_id, score) pairs ranked by BM25."""
        if self._index is None:
            return []

        tokenized_query = self._tokenize(query)
        scores = self._index.get_scores(tokenized_query)

        # Get indices sorted by score descending
        ranked_indices = np.argsort(scores)[::-1][:top_k]

        results = []
        for idx in ranked_indices:
            if scores[idx] > 0:
                results.append((self._chunk_ids[idx], float(scores[idx])))

        return results

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """Simple whitespace + lowercasing tokenizer."""
        return text.lower().split()


class VectorStore:
    """ChromaDB-backed vector store for semantic search.

    Wraps ChromaDB to provide a clean interface for adding chunks
    and querying by embedding similarity. ChromaDB handles the
    approximate nearest neighbor search internally using HNSW.
    """

    def __init__(self, persist_dir: str, collection_name: str) -> None:
        import chromadb

        self._client = chromadb.PersistentClient(path=persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def load_corpus(self) -> list[Chunk]:
        rows = self._collection.get(include=["documents", "metadatas"])
        if not rows["ids"]:
            raise ValueError("Empty collection: run index first")
        return [
            Chunk(chunk_id=key, content=text, metadata=meta or {})
            for key, text, meta in zip(
                rows["ids"], rows["documents"], rows["metadatas"], strict=True
            )
        ]

    def add_chunks(self, chunks: list[Chunk]) -> None:
        """Add chunks with pre-computed embeddings to the vector store."""
        ids = [c.chunk_id for c in chunks]
        embeddings = [c.embedding.tolist() for c in chunks if c.embedding is not None]
        documents = [c.content for c in chunks]
        metadatas = [c.metadata for c in chunks]

        if not embeddings:
            return

        # ChromaDB handles deduplication by ID
        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def query(self, query_embedding: np.ndarray, top_k: int = 40) -> list[tuple[str, float]]:
        """Return top_k (chunk_id, distance) pairs by cosine similarity."""
        results = self._collection.query(
            query_embeddings=[query_embedding.tolist()],
            n_results=min(top_k, self._collection.count()),
            include=["distances"],
        )

        pairs = []
        if results["ids"] and results["distances"]:
            for chunk_id, distance in zip(results["ids"][0], results["distances"][0]):
                # ChromaDB returns cosine distance; convert to similarity
                similarity = 1.0 - distance
                pairs.append((chunk_id, similarity))

        return pairs

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> dict[str, Chunk]:
        """Retrieve full chunk content and metadata by IDs."""
        if not chunk_ids:
            return {}

        results = self._collection.get(
            ids=chunk_ids,
            include=["documents", "metadatas", "embeddings"],
        )

        chunks = {}
        if results["ids"]:
            for i, chunk_id in enumerate(results["ids"]):
                embedding = None
                if results["embeddings"] is not None:
                    embedding = np.array(results["embeddings"][i])
                chunks[chunk_id] = Chunk(
                    chunk_id=chunk_id,
                    content=results["documents"][i] if results["documents"] else "",
                    metadata=results["metadatas"][i] if results["metadatas"] else {},
                    embedding=embedding,
                )

        return chunks

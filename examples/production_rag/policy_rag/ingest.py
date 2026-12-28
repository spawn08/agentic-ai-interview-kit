from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .chunking import AdaptiveChunker
from .indexes import BM25Index, VectorStore
from .records import Chunk, Document


class DocumentLoader:
    """Load documents from a directory of text or Markdown files."""

    SUPPORTED_EXTENSIONS = {".txt", ".md", ".mdx", ".rst"}

    def load(self, source_dir: str) -> list[Document]:
        """Load all supported files from a directory."""
        source_path = Path(source_dir)
        if not source_path.is_dir():
            raise ValueError(f"Source directory does not exist: {source_dir}")

        documents = []
        for file_path in sorted(source_path.rglob("*")):
            if file_path.suffix.lower() in self.SUPPORTED_EXTENSIONS:
                content = file_path.read_text(encoding="utf-8", errors="replace")
                if content.strip():
                    doc_id = file_path.relative_to(source_path).as_posix()
                    documents.append(
                        Document(
                            id=doc_id,
                            content=content,
                            metadata={
                                "source": doc_id,
                                "filename": file_path.name,
                                "extension": file_path.suffix,
                                "size_bytes": file_path.stat().st_size,
                            },
                        )
                    )

        return documents


class IngestionPipeline:
    """Orchestrate document loading, chunking, embedding, and indexing."""

    def __init__(
        self,
        embedder: SentenceTransformer,
        chunker: AdaptiveChunker,
        bm25_index: BM25Index,
        vector_store: VectorStore,
        embedding_batch_size: int = 64,
    ) -> None:
        self.embedder = embedder
        self.chunker = chunker
        self.bm25_index = bm25_index
        self.vector_store = vector_store
        self.embedding_batch_size = embedding_batch_size

    def ingest(self, source_dir: str) -> dict[str, Any]:
        """Ingest all documents from a directory. Returns statistics."""
        start_time = time.time()

        # 1. Load documents
        loader = DocumentLoader()
        documents = loader.load(source_dir)

        # 2. Chunk all documents
        all_chunks: list[Chunk] = []
        for doc in documents:
            chunks = self.chunker.chunk(doc)
            all_chunks.extend(chunks)

        # 3. Compute embeddings in batches
        if not all_chunks:
            raise ValueError("No nonempty documents to index")
        chunk_texts = [c.content for c in all_chunks]
        all_embeddings = self.embedder.encode(
            chunk_texts,
            batch_size=self.embedding_batch_size,
            show_progress_bar=True,
        )
        for chunk, embedding in zip(all_chunks, all_embeddings):
            chunk.embedding = embedding

        # 4. Build BM25 index
        self.bm25_index.build(all_chunks)

        # 5. Index into vector store
        self.vector_store.add_chunks(all_chunks)

        elapsed = time.time() - start_time
        stats = {
            "documents_loaded": len(documents),
            "chunks_created": len(all_chunks),
            "avg_chunk_tokens": (
                sum(c.token_count for c in all_chunks) / len(all_chunks) if all_chunks else 0
            ),
            "ingestion_seconds": round(elapsed, 2),
        }

        return stats

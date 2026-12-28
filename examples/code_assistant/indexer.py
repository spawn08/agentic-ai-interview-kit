"""indexer.py -- Walk a repository, extract symbols, embed chunks, store in ChromaDB."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import chromadb
from config import (
    CHROMA_COLLECTION,
    EMBEDDING_MODEL,
    OPENAI_API_KEY,
    FileChunk,
    detect_language,
    extract_imports,
    extract_symbols,
    should_ignore,
)
from openai import OpenAI

logger = logging.getLogger(__name__)
client = OpenAI(api_key=OPENAI_API_KEY)


class RepoIndexer:
    """Index a repository into ChromaDB for semantic retrieval.

    Walks the file tree, extracts symbols and imports, chunks files,
    generates embeddings via the OpenAI API, and stores everything
    in a local ChromaDB collection.
    """

    def __init__(self, repo_path: str, chroma_path: str = ".code_assistant_index"):
        self.repo_path = os.path.abspath(repo_path)
        self.chroma_client = chromadb.PersistentClient(path=chroma_path)
        self.collection = self.chroma_client.get_or_create_collection(
            name=CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        self.import_graph: dict[str, list[str]] = {}
        self.file_symbols: dict[str, list[str]] = {}

    def index(self) -> dict[str, int]:
        """Walk the repo, chunk files, embed, and store. Returns stats."""
        # This demo owns one dedicated collection; don't mix snapshots.
        if self.collection.count():
            self.chroma_client.delete_collection(CHROMA_COLLECTION)
            self.collection = self.chroma_client.create_collection(
                name=CHROMA_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
        self.import_graph.clear()
        self.file_symbols.clear()
        chunks = self._collect_chunks()
        if not chunks:
            logger.warning("No indexable files found in %s", self.repo_path)
            return {"files": 0, "chunks": 0, "symbols": 0}

        # Embed in batches of 100 (OpenAI API limit for embeddings).
        batch_size = 100
        total_symbols = 0
        unique_files = set()

        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            texts = [c.content for c in batch]
            response = client.embeddings.create(input=texts, model=EMBEDDING_MODEL)
            embeddings = [item.embedding for item in response.data]

            ids = [f"{c.file_path}:{c.start_line}-{c.end_line}" for c in batch]
            metadatas = [
                {
                    "file_path": c.file_path,
                    "language": c.language,
                    "symbols": ", ".join(c.symbols),
                    "start_line": c.start_line,
                    "end_line": c.end_line,
                }
                for c in batch
            ]

            self.collection.upsert(
                ids=ids,
                documents=texts,
                embeddings=embeddings,
                metadatas=metadatas,
            )

            for c in batch:
                unique_files.add(c.file_path)
                total_symbols += len(c.symbols)

        stats = {
            "files": len(unique_files),
            "chunks": len(chunks),
            "symbols": total_symbols,
        }
        logger.info(
            "Indexed %d files, %d chunks, %d symbols",
            stats["files"],
            stats["chunks"],
            stats["symbols"],
        )
        return stats

    # -- Private helpers -------------------------------------------------------

    def _collect_chunks(self) -> list[FileChunk]:
        """Walk the repo and produce FileChunk objects for every indexable file."""
        chunks: list[FileChunk] = []

        for root, dirs, files in os.walk(self.repo_path):
            # Prune ignored directories in-place so os.walk skips them.
            dirs[:] = [d for d in dirs if not should_ignore(d)]

            for fname in files:
                full_path = os.path.join(root, fname)
                rel_path = os.path.relpath(full_path, self.repo_path)

                if should_ignore(rel_path) or Path(full_path).is_symlink():
                    continue

                language = detect_language(rel_path)
                if language in ("text",):
                    continue  # Skip unknown file types.

                try:
                    content = Path(full_path).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                if not content.strip() or len(content) > 200_000:
                    continue  # Skip empty or enormous files.

                symbols = extract_symbols(content, language)
                self.file_symbols[rel_path] = symbols

                imports = extract_imports(content, language)
                self.import_graph[rel_path] = imports

                file_chunks = self._chunk_file(rel_path, content, language, symbols)
                chunks.extend(file_chunks)

        return chunks

    def _chunk_file(
        self,
        rel_path: str,
        content: str,
        language: str,
        all_symbols: list[str],
        max_lines: int = 80,
        overlap: int = 10,
    ) -> list[FileChunk]:
        """Split a file into overlapping line-based chunks."""
        lines = content.splitlines()
        chunks: list[FileChunk] = []

        if len(lines) <= max_lines:
            chunks.append(
                FileChunk(
                    file_path=rel_path,
                    content=content,
                    symbols=all_symbols,
                    language=language,
                    start_line=1,
                    end_line=len(lines),
                )
            )
            return chunks

        start = 0
        while start < len(lines):
            end = min(start + max_lines, len(lines))
            chunk_lines = lines[start:end]
            chunk_content = "\n".join(chunk_lines)

            # Find symbols that appear in this chunk.
            chunk_symbols = [s for s in all_symbols if s in chunk_content]

            chunks.append(
                FileChunk(
                    file_path=rel_path,
                    content=chunk_content,
                    symbols=chunk_symbols,
                    language=language,
                    start_line=start + 1,
                    end_line=end,
                )
            )

            if end == len(lines):
                break
            start += max_lines - overlap

        return chunks

"""context_builder.py -- Select and assemble the most relevant files for a task."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import chromadb
from config import (
    CHROMA_COLLECTION,
    EMBEDDING_MODEL,
    MAX_CONTEXT_TOKENS,
    OPENAI_API_KEY,
    count_tokens,
)
from openai import OpenAI

logger = logging.getLogger(__name__)
client = OpenAI(api_key=OPENAI_API_KEY)


class ContextBuilder:
    """Build a token-budget-aware context string from the indexed repository.

    Given a natural language task description, this class:
    1. Embeds the task.
    2. Queries ChromaDB for the most similar file chunks.
    3. Expands the result set with related files (imports, test files).
    4. Fits the final selection within the token budget.
    5. Returns a formatted context string with file contents.
    """

    def __init__(
        self,
        repo_path: str,
        import_graph: dict[str, list[str]],
        chroma_path: str = ".code_assistant_index",
    ):
        self.repo_path = os.path.abspath(repo_path)
        self.import_graph = import_graph
        chroma_client = chromadb.PersistentClient(path=chroma_path)
        self.collection = chroma_client.get_or_create_collection(
            name=CHROMA_COLLECTION,
        )

    def build_context(
        self, task: str, max_tokens: int = MAX_CONTEXT_TOKENS
    ) -> tuple[str, list[str]]:
        """Build the context string for the given task.

        Returns:
            A tuple of (formatted_context, list_of_selected_file_paths).
        """
        # Step 1: Embed the task and query for similar chunks.
        response = client.embeddings.create(input=[task], model=EMBEDDING_MODEL)
        task_embedding = response.data[0].embedding

        results = self.collection.query(
            query_embeddings=[task_embedding],
            n_results=min(15, self.collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        # Step 2: Rank unique files by best chunk distance.
        file_scores: dict[str, float] = {}
        for meta, distance in zip(results["metadatas"][0], results["distances"][0]):
            fp = meta["file_path"]
            # ChromaDB cosine distance: lower is more similar.
            if fp not in file_scores or distance < file_scores[fp]:
                file_scores[fp] = distance

        # Step 3: Expand with related files (imports, test counterparts).
        expanded: dict[str, float] = dict(file_scores)
        for fp, score in list(file_scores.items()):
            for related in self._find_related_files(fp):
                if related not in expanded:
                    expanded[related] = score + 0.15  # Slight penalty for indirect match.

        # Step 4: Sort by score (ascending -- lower distance is better).
        ranked = sorted(expanded.items(), key=lambda x: x[1])

        # Step 5: Fit within the token budget.
        selected_files, context_str = self._fit_to_budget(ranked, max_tokens)

        logger.info(
            "Context built: %d files selected (%d tokens)",
            len(selected_files),
            count_tokens(context_str),
        )
        return context_str, selected_files

    def _find_related_files(self, file_path: str) -> list[str]:
        """Find files related to the given file via imports and test naming."""
        related: list[str] = []

        # Direct imports from the import graph.
        for imp in self.import_graph.get(file_path, []):
            # Try to resolve relative import to a file path.
            candidate = imp.replace(".", os.sep)
            for ext in [".py", ".js", ".ts", ".go", ".java", ""]:
                full = candidate + ext
                if os.path.isfile(os.path.join(self.repo_path, full)):
                    related.append(full)
                    break

        # Test file counterparts: foo.py <-> test_foo.py / tests/test_foo.py
        name = Path(file_path).stem
        parent = str(Path(file_path).parent)
        if name.startswith("test_"):
            # This is a test file -- find the source.
            source_name = name[5:]  # Strip test_ prefix.
            candidates = [
                str(Path(parent) / f"{source_name}.py"),
                f"src/{source_name}.py",
                f"{source_name}.py",
            ]
            for c in candidates:
                if os.path.isfile(os.path.join(self.repo_path, c)):
                    related.append(c)
                    break
        else:
            # This is a source file -- find its test.
            test_candidates = [
                str(Path(parent) / f"test_{name}.py"),
                f"tests/test_{name}.py",
                f"test/test_{name}.py",
                str(Path(parent) / f"{name}_test.py"),
            ]
            for c in test_candidates:
                if os.path.isfile(os.path.join(self.repo_path, c)):
                    related.append(c)
                    break

        return [os.path.normpath(p) for p in related if os.path.normpath(p) in self.import_graph]

    def _fit_to_budget(
        self, ranked: list[tuple[str, float]], max_tokens: int
    ) -> tuple[list[str], str]:
        """Select files that fit within the token budget and format them."""
        selected: list[str] = []
        parts: list[str] = []

        for file_path, _score in ranked:
            if file_path not in self.import_graph:
                continue
            full_path = os.path.join(self.repo_path, file_path)
            try:
                content = Path(full_path).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            file_block = f"### {file_path}\n```\n{content}\n```"
            if count_tokens("\n\n".join(parts + [file_block])) > max_tokens:
                # Try a truncated version (first 60 lines).
                truncated_lines = content.splitlines()[:60]
                truncated = "\n".join(truncated_lines)
                file_block = f"### {file_path} (truncated)\n```\n{truncated}\n```"
                if count_tokens("\n\n".join(parts + [file_block])) > max_tokens:
                    continue  # Skip entirely if even truncated version doesn't fit.

            selected.append(file_path)
            parts.append(file_block)

        context_str = "\n\n".join(parts)
        return selected, context_str

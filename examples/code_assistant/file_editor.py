"""file_editor.py -- Safe file reading, editing, creation, and rollback."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class EditOperation:
    """A single search-and-replace edit within a file."""

    file_path: str
    search: str
    replace: str


@dataclass
class FileEditor:
    """Utilities for safe file editing with backup and rollback.

    Every file is backed up before its first edit so that catastrophic
    failures can be rolled back to the original state.
    """

    repo_path: str
    backups: dict[Path, bytes | None] = field(default_factory=dict)

    def _path(self, name: str) -> Path:
        root = Path(self.repo_path).resolve(strict=True)
        rel = Path(name)
        if rel.anchor or not rel.parts or any(p.startswith(".") or ":" in p for p in rel.parts):
            raise ValueError(f"Expected a non-hidden relative path: {name}")
        target = root / rel
        if target.resolve() != target or not target.resolve().is_relative_to(root):
            raise ValueError(f"Unexpected path or link: {name}")
        return target

    def read_file(self, rel_path: str) -> str:
        """Read and return the content of a file relative to the repo root."""
        return self._path(rel_path).read_text(encoding="utf-8")

    def apply_edit(self, edit: EditOperation) -> bool:
        """Apply a search/replace edit to a file. Returns True on success."""
        path = self._path(edit.file_path)
        if not path.is_file():
            return False
        content = path.read_text(encoding="utf-8")
        if not edit.search or content.count(edit.search) != 1 or edit.search == edit.replace:
            return False
        self.backups.setdefault(path, path.read_bytes())
        path.write_text(content.replace(edit.search, edit.replace, 1), encoding="utf-8")
        logger.info("Applied edit to %s", edit.file_path)
        return True

    def create_file(self, rel_path: str, content: str) -> bool:
        """Never overwrite an existing file on a create request."""
        path = self._path(rel_path)
        if path.exists():
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as out:
            self.backups[path] = None
            out.write(content)
        logger.info("Created file: %s", rel_path)
        return True

    def rollback(self) -> int:
        """Restore all backed-up files. Returns the number of files restored."""
        restored = 0
        for path, original in self.backups.items():
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
            restored += 1
        self.backups.clear()
        return restored

    def cleanup_backups(self) -> None:
        """Forget the in-memory snapshots after passing tests."""
        self.backups.clear()

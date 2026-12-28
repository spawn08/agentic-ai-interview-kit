"""config.py -- Configuration and shared utilities for the code assistant."""

from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ["AGENT_MODEL"]
EMBEDDING_MODEL = os.environ["AGENT_EMBEDDING_MODEL"]
MAX_FIX_ITERATIONS = 3
MAX_CONTEXT_TOKENS = 12000
CHROMA_COLLECTION = "repo_index"

# Files and directories to skip during indexing.
DEFAULT_IGNORE_PATTERNS = [
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "*.pyc",
    "*.pyo",
    "*.so",
    "*.dylib",
    "*.dll",
    "*.exe",
    ".env*",
    ".code_assistant_index",
    ".pytest_cache",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.svg",
    "*.woff",
    "*.woff2",
    "*.ttf",
    "*.eot",
    "*.zip",
    "*.tar",
    "*.gz",
    "*.bz2",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    ".DS_Store",
    "Thumbs.db",
]


@dataclass
class FileChunk:
    """A chunk of a source file with metadata for embedding and retrieval."""

    file_path: str
    content: str
    symbols: list[str] = field(default_factory=list)
    language: str = ""
    start_line: int = 0
    end_line: int = 0


def should_ignore(path: str, ignore_patterns: list[str] | None = None) -> bool:
    """Return True if the path matches any ignore pattern."""
    patterns = ignore_patterns or DEFAULT_IGNORE_PATTERNS
    name = os.path.basename(path)
    for pattern in patterns:
        if fnmatch.fnmatch(name, pattern):
            return True
        if pattern in path.split(os.sep):
            return True
    return False


def detect_language(file_path: str) -> str:
    """Map a file extension to a language identifier."""
    ext_map = {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".jsx": "javascript",
        ".tsx": "typescript",
        ".go": "go",
        ".rs": "rust",
        ".java": "java",
        ".rb": "ruby",
        ".cpp": "cpp",
        ".c": "c",
        ".h": "c",
        ".cs": "csharp",
        ".swift": "swift",
        ".kt": "kotlin",
        ".sh": "bash",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".json": "json",
        ".toml": "toml",
        ".md": "markdown",
    }
    ext = Path(file_path).suffix.lower()
    return ext_map.get(ext, "text")


def count_tokens(text: str) -> int:
    """Approximate token count using tiktoken for the cl100k_base encoding."""
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode_ordinary(text))


SYMBOL_PATTERNS = {
    "python": [
        (r"^class\s+(\w+)", "class"),
        (r"^def\s+(\w+)", "function"),
        (r"^async\s+def\s+(\w+)", "function"),
    ],
    "javascript": [
        (r"(?:class|const|let|var|function)\s+(\w+)", "symbol"),
        (r"export\s+(?:default\s+)?(?:class|function|const)\s+(\w+)", "symbol"),
    ],
    "typescript": [
        (r"(?:class|const|let|var|function|interface|type|enum)\s+(\w+)", "symbol"),
        (r"export\s+(?:default\s+)?(?:class|function|const|interface|type)\s+(\w+)", "symbol"),
    ],
    "go": [
        (r"^func\s+(?:\(\w+\s+\*?\w+\)\s+)?(\w+)", "function"),
        (r"^type\s+(\w+)\s+struct", "struct"),
        (r"^type\s+(\w+)\s+interface", "interface"),
    ],
    "java": [
        (r"(?:public|private|protected)?\s*class\s+(\w+)", "class"),
        (r"(?:public|private|protected)\s+\w+\s+(\w+)\s*\(", "method"),
    ],
}


def extract_symbols(content: str, language: str) -> list[str]:
    """Extract top-level symbol names from source code using regex patterns."""
    symbols = []
    patterns = SYMBOL_PATTERNS.get(language, [])
    for line in content.splitlines():
        stripped = line.rstrip()
        for pattern, _ in patterns:
            match = re.match(pattern, stripped)
            if match:
                symbols.append(match.group(1))
    return symbols


IMPORT_PATTERNS = {
    "python": [
        r"^from\s+([\w.]+)\s+import",
        r"^import\s+([\w.]+)",
    ],
    "javascript": [
        r"(?:import|require)\s*\(?['\"]([^'\"]+)['\"]",
    ],
    "typescript": [
        r"import\s+.*?from\s+['\"]([^'\"]+)['\"]",
    ],
    "go": [
        r'"([^"]+)"',
    ],
}


def extract_imports(content: str, language: str) -> list[str]:
    """Extract import/dependency paths from source code."""
    imports = []
    patterns = IMPORT_PATTERNS.get(language, [])
    for line in content.splitlines():
        for pattern in patterns:
            match = re.search(pattern, line)
            if match:
                imports.append(match.group(1))
    return imports

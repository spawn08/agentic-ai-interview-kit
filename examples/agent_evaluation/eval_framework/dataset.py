"""eval_framework/dataset.py -- Versioned evaluation dataset management."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


@dataclass
class EvalCase:
    """A single evaluation test case.

    Fields:
        case_id: Unique identifier. Use deterministic IDs (hash of input) so the
                 same logical test case keeps its ID across dataset versions.
        input: The user message or query sent to the agent.
        expected_output: Ground truth answer, if available. Many agentic tasks
                        have no single correct answer -- leave None and rely on
                        LLM-judge scoring instead.
        reference_context: Documents the agent should ground its answer in.
                          Used for groundedness/faithfulness evaluation.
        tags: Categorical labels for slicing results (e.g., ["refund", "complex"]).
        difficulty: Subjective difficulty level for stratified analysis.
        metadata: Arbitrary key-value pairs (source, author, creation date).
    """

    case_id: str
    input: str
    expected_output: Optional[str] = None
    reference_context: Optional[list[str]] = None
    tags: list[str] = field(default_factory=list)
    difficulty: str = "medium"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DatasetVersion:
    """A versioned snapshot of an evaluation dataset."""

    name: str
    version: str
    cases: list[EvalCase]
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    description: str = ""
    content_hash: str = ""

    def __post_init__(self) -> None:
        if not self.content_hash:
            self.content_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        """Deterministic hash of all case inputs and expected outputs.

        This hash changes when test content changes but NOT when metadata
        changes. It answers: "am I evaluating against the same test cases?"
        """
        parts = sorted(f"{c.case_id}|{c.input}|{c.expected_output or ''}" for c in self.cases)
        combined = "\n".join(parts)
        return hashlib.sha256(combined.encode()).hexdigest()[:16]


class DatasetManager:
    """Manages versioned evaluation datasets.

    Dataset versioning matters because: if you change your test cases and your
    scores improve, did the agent get better or did the test get easier?
    Versioned datasets make this question answerable.

    Storage format: JSONL files in a directory structure:
        datasets/{name}/v{version}.jsonl
        datasets/{name}/manifest.json
    """

    def __init__(self, base_dir: str | Path = "datasets") -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def load(self, name: str, version: str) -> DatasetVersion:
        """Load a specific dataset version from JSONL."""
        file_path = self._base_dir / name / f"v{version}.jsonl"
        if not file_path.exists():
            raise FileNotFoundError(f"Dataset {name} v{version} not found at {file_path}")

        cases: list[EvalCase] = []
        with open(file_path, "r") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                    case = self._parse_case(raw)
                    cases.append(case)
                except (json.JSONDecodeError, KeyError, TypeError) as exc:
                    raise ValueError(f"Invalid case at {file_path}:{line_num}: {exc}") from exc

        # Load manifest for metadata
        manifest = self._load_manifest(name)
        description = manifest.get("versions", {}).get(version, {}).get("description", "")

        return DatasetVersion(
            name=name,
            version=version,
            cases=cases,
            description=description,
        )

    def save(self, dataset: DatasetVersion) -> Path:
        """Save a dataset version to JSONL."""
        dataset_dir = self._base_dir / dataset.name
        dataset_dir.mkdir(parents=True, exist_ok=True)

        file_path = dataset_dir / f"v{dataset.version}.jsonl"
        with open(file_path, "w") as f:
            for case in dataset.cases:
                record = {
                    "case_id": case.case_id,
                    "input": case.input,
                    "expected_output": case.expected_output,
                    "reference_context": case.reference_context,
                    "tags": case.tags,
                    "difficulty": case.difficulty,
                    "metadata": case.metadata,
                }
                f.write(json.dumps(record) + "\n")

        # Update manifest
        self._update_manifest(dataset)
        return file_path

    def list_versions(self, name: str) -> list[str]:
        """List all available versions for a dataset."""
        dataset_dir = self._base_dir / name
        if not dataset_dir.exists():
            return []
        return sorted(p.stem.lstrip("v") for p in dataset_dir.glob("v*.jsonl"))

    def filter_cases(
        self,
        dataset: DatasetVersion,
        tags: Optional[list[str]] = None,
        difficulty: Optional[str] = None,
    ) -> list[EvalCase]:
        """Filter cases by tags and/or difficulty for targeted evaluation."""
        cases = dataset.cases
        if tags:
            tag_set = set(tags)
            cases = [c for c in cases if tag_set.intersection(c.tags)]
        if difficulty:
            cases = [c for c in cases if c.difficulty == difficulty]
        return cases

    @staticmethod
    def _parse_case(raw: dict[str, Any]) -> EvalCase:
        """Parse a raw JSON dict into an EvalCase with validation."""
        if "case_id" not in raw or "input" not in raw:
            raise KeyError("case_id and input are required fields")
        return EvalCase(
            case_id=raw["case_id"],
            input=raw["input"],
            expected_output=raw.get("expected_output"),
            reference_context=raw.get("reference_context"),
            tags=raw.get("tags", []),
            difficulty=raw.get("difficulty", "medium"),
            metadata=raw.get("metadata", {}),
        )

    def _load_manifest(self, name: str) -> dict[str, Any]:
        """Load the dataset manifest file."""
        manifest_path = self._base_dir / name / "manifest.json"
        if manifest_path.exists():
            with open(manifest_path) as f:
                return json.load(f)
        return {}

    def _update_manifest(self, dataset: DatasetVersion) -> None:
        """Update the manifest with version metadata."""
        manifest = self._load_manifest(dataset.name)
        if "versions" not in manifest:
            manifest["versions"] = {}
        manifest["versions"][dataset.version] = {
            "created_at": dataset.created_at,
            "description": dataset.description,
            "content_hash": dataset.content_hash,
            "case_count": len(dataset.cases),
        }
        manifest["name"] = dataset.name
        manifest["latest_version"] = dataset.version

        manifest_path = self._base_dir / dataset.name / "manifest.json"
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

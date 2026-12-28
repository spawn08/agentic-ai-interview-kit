from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import numpy as np

from .tokens import count_tokens


@dataclass
class Document:
    """A raw document before chunking."""

    id: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            self.id = hashlib.sha256(self.content.encode()).hexdigest()[:16]


@dataclass
class Chunk:
    """A chunk produced by the adaptive chunker."""

    chunk_id: str
    content: str
    embedding: Optional[np.ndarray] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    token_count: int = 0

    def __post_init__(self) -> None:
        if not self.chunk_id:
            self.chunk_id = hashlib.sha256(self.content.encode()).hexdigest()[:16]
        if self.token_count == 0:
            self.token_count = count_tokens(self.content)


@dataclass
class ScoredChunk:
    """A chunk with retrieval and reranking scores attached."""

    chunk: Chunk
    bm25_rank: Optional[int] = None
    semantic_rank: Optional[int] = None
    rrf_score: float = 0.0
    rerank_score: float = 0.0


@dataclass
class VerifiedClaim:
    """A single claim from the generated response with grounding information."""

    text: str
    grounded: bool
    citation_source: Optional[str] = None
    citation_chunk_id: Optional[str] = None
    confidence: float = 0.0


@dataclass
class VerifiedResponse:
    """The full response after citation verification."""

    claims: list[VerifiedClaim]
    grounding_ratio: float = 0.0
    flagged_hallucinations: list[VerifiedClaim] = field(default_factory=list)

    def format_with_citations(self) -> str:
        """Format the response with inline citation markers."""
        parts = []
        sources_seen: dict[str, int] = {}
        source_counter = 0

        for claim in self.claims:
            if claim.grounded and claim.citation_source:
                if claim.citation_source not in sources_seen:
                    source_counter += 1
                    sources_seen[claim.citation_source] = source_counter
                ref_num = sources_seen[claim.citation_source]
                parts.append(f"{claim.text} [{ref_num}]")
            else:
                parts.append(claim.text)

        # Append source list
        formatted = " ".join(parts)
        if sources_seen:
            formatted += "\n\nSources:\n"
            for source, num in sorted(sources_seen.items(), key=lambda x: x[1]):
                formatted += f"  [{num}] {source}\n"

        return formatted


@dataclass
class RAGResult:
    """Complete result from the RAG pipeline including provenance."""

    answer: str
    sources: list[ScoredChunk]
    grounding_ratio: float
    hallucination_flags: list[VerifiedClaim]
    metrics: dict[str, Any] = field(default_factory=dict)


class PipelineStage(Enum):
    """Enumeration of pipeline stages for metrics collection."""

    QUERY_EXPANSION = "query_expansion"
    BM25_RETRIEVAL = "bm25_retrieval"
    SEMANTIC_RETRIEVAL = "semantic_retrieval"
    RANK_FUSION = "rank_fusion"
    RERANKING = "reranking"
    CONTEXT_BUILDING = "context_building"
    GENERATION = "generation"
    CITATION_VERIFICATION = "citation_verification"

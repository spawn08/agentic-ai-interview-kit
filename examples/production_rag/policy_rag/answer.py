from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from openai import OpenAI

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

from .citations import CitationVerifier
from .config import CROSS_ENCODER_MODEL, OPENAI_MODEL
from .expansion import QueryExpander
from .indexes import BM25Index, VectorStore
from .records import PipelineStage, RAGResult, ScoredChunk
from .rerank import CrossEncoderReranker
from .retrieval import HybridRetriever
from .tokens import count_tokens


class RAGPipeline:
    """End-to-end RAG pipeline with full observability.

    Pipeline stages:
    1. Query expansion (original + keywords + HyDE)
    2. Hybrid retrieval (BM25 + semantic, fused with RRF)
    3. Deduplication across expanded queries
    4. Cross-encoder reranking
    5. Context assembly (respects token budget)
    6. LLM generation with structured prompt
    7. Citation verification

    Each stage emits timing metrics. The final result includes the answer,
    source provenance, grounding ratio, and any hallucination flags.
    """

    SYSTEM_PROMPT = (
        "You are a helpful assistant that answers questions based ONLY on "
        "the provided context. If the context does not contain enough "
        "information to answer the question, say so explicitly. Do not "
        "make up information. Cite the source document when making claims."
    )

    def __init__(
        self,
        embedder: SentenceTransformer,
        bm25_index: BM25Index,
        vector_store: VectorStore,
        llm_client: OpenAI,
        model: str = OPENAI_MODEL,
        reranker_model: str = CROSS_ENCODER_MODEL,
        max_context_tokens: int = 3000,
    ) -> None:
        self.embedder = embedder
        self.retriever = HybridRetriever(bm25_index, vector_store, embedder)
        self.reranker = CrossEncoderReranker(model_name=reranker_model)
        self.expander = QueryExpander(llm_client, model)
        self.verifier = CitationVerifier(embedder)
        self.llm = llm_client
        self.model = model
        self.max_context_tokens = max_context_tokens
        self._metrics: dict[str, Any] = {}

    def query(self, question: str, top_k: int = 5) -> RAGResult:
        """Run the full RAG pipeline for a question."""
        self._metrics = {}
        total_start = time.time()

        # 1. Query expansion
        stage_start = time.time()
        queries = self.expander.expand(question)
        self._record_metric(
            PipelineStage.QUERY_EXPANSION,
            time.time() - stage_start,
            {"num_queries": len(queries)},
        )

        # 2. Hybrid retrieval across all expanded queries
        stage_start = time.time()
        all_candidates: list[ScoredChunk] = []
        for q in queries:
            candidates = self.retriever.retrieve(q, top_k=20)
            all_candidates.extend(candidates)
        self._record_metric(
            PipelineStage.BM25_RETRIEVAL,
            time.time() - stage_start,
            {"total_candidates": len(all_candidates)},
        )

        # 3. Deduplicate by chunk_id, keeping the highest RRF score
        stage_start = time.time()
        unique = self._deduplicate(all_candidates)
        self._record_metric(
            PipelineStage.RANK_FUSION,
            time.time() - stage_start,
            {"unique_candidates": len(unique)},
        )

        # 4. Cross-encoder reranking
        stage_start = time.time()
        reranked = self.reranker.rerank(question, unique, top_k=top_k)
        self._record_metric(
            PipelineStage.RERANKING,
            time.time() - stage_start,
            {"reranked_count": len(reranked)},
        )

        # 5. Context assembly (respect token budget)
        stage_start = time.time()
        context_text, included = self._build_context(reranked)
        self._record_metric(
            PipelineStage.CONTEXT_BUILDING,
            time.time() - stage_start,
            {"context_tokens": count_tokens(context_text)},
        )

        # 6. LLM generation
        stage_start = time.time()
        prompt = self._build_prompt(question, context_text)
        response = self.llm.chat.completions.create(
            model=self.model,
            temperature=0.0,
            messages=prompt,
        )
        answer_text = response.choices[0].message.content.strip()
        self._record_metric(
            PipelineStage.GENERATION,
            time.time() - stage_start,
            {
                "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                "completion_tokens": response.usage.completion_tokens if response.usage else 0,
            },
        )

        # 7. Citation verification
        stage_start = time.time()
        context_chunks = [sc.chunk for sc in included]
        verified = self.verifier.verify(answer_text, context_chunks)
        self._record_metric(
            PipelineStage.CITATION_VERIFICATION,
            time.time() - stage_start,
            {
                "grounding_ratio": verified.grounding_ratio,
                "num_hallucinations": len(verified.flagged_hallucinations),
            },
        )

        # Total pipeline time
        self._metrics["total_latency_seconds"] = time.time() - total_start

        return RAGResult(
            answer=verified.format_with_citations(),
            sources=included,
            grounding_ratio=verified.grounding_ratio,
            hallucination_flags=verified.flagged_hallucinations,
            metrics=self._metrics,
        )

    def _deduplicate(self, candidates: list[ScoredChunk]) -> list[ScoredChunk]:
        """Deduplicate candidates by chunk_id, keeping the highest RRF score."""
        best: dict[str, ScoredChunk] = {}
        for candidate in candidates:
            cid = candidate.chunk.chunk_id
            if cid not in best or candidate.rrf_score > best[cid].rrf_score:
                best[cid] = candidate
        return list(best.values())

    def _build_context(self, scored_chunks: list[ScoredChunk]) -> tuple[str, list[ScoredChunk]]:
        """Verify only the numbered passages actually sent to the generator."""
        context = ""
        included = []
        for sc in scored_chunks:
            source = sc.chunk.metadata.get("source_document_id", "unknown")
            passage = f"[{len(included) + 1}] Source: {source}\n{sc.chunk.content}"
            candidate = f"{context}\n\n---\n\n{passage}" if context else passage
            if count_tokens(candidate) <= self.max_context_tokens:
                context = candidate
                included.append(sc)
        return context, included

    def _build_prompt(self, question: str, context: str) -> list[dict[str, str]]:
        """Build the chat messages for the LLM."""
        return [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Context:\n{context}\n\n"
                    f"Question: {question}\n\n"
                    "Answer the question based ONLY on the context above. "
                    "If the context does not contain the answer, say "
                    "'I don't have enough information to answer this question.'"
                ),
            },
        ]

    def _record_metric(
        self,
        stage: PipelineStage,
        elapsed_seconds: float,
        extra: dict[str, Any],
    ) -> None:
        """Record timing and metadata for a pipeline stage."""
        self._metrics[stage.value] = {
            "latency_seconds": round(elapsed_seconds, 4),
            **extra,
        }

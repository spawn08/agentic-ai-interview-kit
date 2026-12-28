from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from openai import OpenAI

from .answer import RAGPipeline
from .config import OPENAI_MODEL


@dataclass
class EvalSample:
    """A single evaluation sample with a question and known relevant document IDs."""

    question: str
    relevant_doc_ids: list[str]
    expected_answer: Optional[str] = None


@dataclass
class EvalResult:
    """Aggregated evaluation results across all samples."""

    recall_at_k: float
    mrr: float
    faithfulness: float
    answer_relevance: float
    avg_grounding_ratio: float
    num_samples: int
    per_sample: list[dict[str, Any]] = field(default_factory=list)


class RAGEvaluator:
    """Evaluates RAG pipeline quality across retrieval and generation dimensions.

    Retrieval metrics (no LLM needed):
    - Recall@K: what fraction of relevant documents were retrieved in top K?
      Formula: |relevant intersect retrieved| / |relevant|
      A recall@5 of 0.8 means 80% of relevant docs appear in the top 5.

    - MRR (Mean Reciprocal Rank): how high was the first relevant document?
      Formula: 1/rank of first relevant document, averaged across queries.
      MRR of 0.5 means the first relevant doc is at rank 2 on average.

    Generation metrics (requires LLM judge):
    - Faithfulness: does the answer stick to the retrieved context?
      Scored 0-1 by an LLM judge comparing answer claims to context.

    - Answer relevance: does the answer actually address the question?
      Scored 0-1 by an LLM judge comparing answer to question.

    - Grounding ratio: what fraction of claims have valid citations?
      Computed automatically by the CitationVerifier, no LLM judge needed.
    """

    def __init__(
        self,
        pipeline: RAGPipeline,
        llm_client: OpenAI,
        model: str = OPENAI_MODEL,
    ) -> None:
        self.pipeline = pipeline
        self.llm = llm_client
        self.model = model

    def evaluate(self, samples: list[EvalSample], top_k: int = 5) -> EvalResult:
        """Run evaluation across all samples and aggregate metrics."""
        recall_scores: list[float] = []
        mrr_scores: list[float] = []
        faithfulness_scores: list[float] = []
        relevance_scores: list[float] = []
        grounding_ratios: list[float] = []
        per_sample_results: list[dict[str, Any]] = []

        for sample in samples:
            result = self.pipeline.query(sample.question, top_k=top_k)

            # Retrieval metrics
            retrieved_doc_ids = [
                sc.chunk.metadata.get("source_document_id", "") for sc in result.sources
            ]

            recall = self._recall_at_k(sample.relevant_doc_ids, retrieved_doc_ids, top_k)
            recall_scores.append(recall)

            mrr = self._mrr(sample.relevant_doc_ids, retrieved_doc_ids)
            mrr_scores.append(mrr)

            # Generation metrics
            faithfulness = self._judge_faithfulness(
                result.answer,
                " ".join(sc.chunk.content for sc in result.sources),
            )
            faithfulness_scores.append(faithfulness)

            relevance = self._judge_answer_relevance(sample.question, result.answer)
            relevance_scores.append(relevance)

            grounding_ratios.append(result.grounding_ratio)

            per_sample_results.append(
                {
                    "question": sample.question,
                    "recall_at_k": recall,
                    "mrr": mrr,
                    "faithfulness": faithfulness,
                    "answer_relevance": relevance,
                    "grounding_ratio": result.grounding_ratio,
                    "num_hallucinations": len(result.hallucination_flags),
                    "latency": result.metrics.get("total_latency_seconds", 0),
                }
            )

        n = len(samples) if samples else 1
        return EvalResult(
            recall_at_k=sum(recall_scores) / n,
            mrr=sum(mrr_scores) / n,
            faithfulness=sum(faithfulness_scores) / n,
            answer_relevance=sum(relevance_scores) / n,
            avg_grounding_ratio=sum(grounding_ratios) / n,
            num_samples=len(samples),
            per_sample=per_sample_results,
        )

    @staticmethod
    def _recall_at_k(relevant: list[str], retrieved: list[str], k: int) -> float:
        """Compute recall at K."""
        if not relevant:
            return 0.0
        retrieved_set = set(retrieved[:k])
        relevant_set = set(relevant)
        return len(relevant_set & retrieved_set) / len(relevant_set)

    @staticmethod
    def _mrr(relevant: list[str], retrieved: list[str]) -> float:
        """Compute mean reciprocal rank (for a single query)."""
        relevant_set = set(relevant)
        for rank, doc_id in enumerate(retrieved, start=1):
            if doc_id in relevant_set:
                return 1.0 / rank
        return 0.0

    def _judge_faithfulness(self, answer: str, context: str) -> float:
        """Use an LLM judge to score faithfulness (0-1)."""
        response = self.llm.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=10,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an evaluation judge. Score how faithfully "
                        "the answer sticks to the provided context. Score "
                        "from 0.0 (completely unfaithful, contains claims "
                        "not in context) to 1.0 (every claim is supported "
                        "by the context). Output ONLY a decimal number."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Context:\n{context[:3000]}\n\nAnswer:\n{answer}\n\nFaithfulness score:"
                    ),
                },
            ],
        )
        try:
            return float(response.choices[0].message.content.strip())
        except ValueError:
            return 0.0

    def _judge_answer_relevance(self, question: str, answer: str) -> float:
        """Use an LLM judge to score answer relevance (0-1)."""
        response = self.llm.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=10,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an evaluation judge. Score how relevant "
                        "the answer is to the question. Score from 0.0 "
                        "(completely irrelevant) to 1.0 (directly and "
                        "completely answers the question). Output ONLY "
                        "a decimal number."
                    ),
                },
                {
                    "role": "user",
                    "content": (f"Question: {question}\n\nAnswer:\n{answer}\n\nRelevance score:"),
                },
            ],
        )
        try:
            return float(response.choices[0].message.content.strip())
        except ValueError:
            return 0.0

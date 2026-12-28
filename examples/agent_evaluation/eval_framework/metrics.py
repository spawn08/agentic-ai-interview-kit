"""eval_framework/metrics.py -- Fast deterministic metrics (no LLM calls)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np


@dataclass
class ToolCall:
    """Represents a single tool call made by an agent."""

    name: str
    arguments: dict[str, Any]
    result: Optional[str] = None


@dataclass
class AgentOutput:
    """Structured output from an agent execution."""

    response: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    latency_ms: float = 0.0
    token_count: int = 0
    cost_usd: float = 0.0
    step_count: int = 0
    intermediate_steps: list[str] = field(default_factory=list)


@dataclass
class MetricResult:
    """Result of computing a single metric."""

    name: str
    value: float
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class DeterministicMetricReport:
    """Collection of all deterministic metrics for one evaluation run."""

    case_id: str
    metrics: dict[str, MetricResult] = field(default_factory=dict)


class DeterministicMetrics:
    """Fast, reproducible metrics that don't require an LLM call.

    These run on every CI build. LLM-judge metrics run nightly (expensive).

    The two-tier strategy: deterministic metrics catch regressions fast (seconds).
    LLM-judge metrics catch subtle quality issues slowly (minutes, dollars).

    Metrics computed:
    - tool_call_accuracy: Did the agent call the right tools with right params?
    - cost_usd: Cost of the agent execution in dollars
    - latency_percentiles: p50, p95, p99 latency across all cases
    - step_count_distribution: How many reasoning steps the agent took
    - hallucination_rate: Claims not grounded in context (simple NLI heuristic)
    - response_length: Token count distribution
    """

    def compute_case_metrics(
        self,
        case_id: str,
        agent_output: AgentOutput,
        expected_tools: Optional[list[ToolCall]] = None,
        reference_context: Optional[list[str]] = None,
    ) -> DeterministicMetricReport:
        """Compute all deterministic metrics for a single case."""
        report = DeterministicMetricReport(case_id=case_id)

        # Tool call accuracy
        if expected_tools is not None:
            report.metrics["tool_call_accuracy"] = self._tool_call_accuracy(
                agent_output.tool_calls, expected_tools
            )

        # Cost
        report.metrics["cost_usd"] = MetricResult(
            name="cost_usd",
            value=agent_output.cost_usd,
        )

        # Latency
        report.metrics["latency_ms"] = MetricResult(
            name="latency_ms",
            value=agent_output.latency_ms,
        )

        # Step count
        report.metrics["step_count"] = MetricResult(
            name="step_count",
            value=float(agent_output.step_count),
        )

        # Response length
        report.metrics["response_length"] = MetricResult(
            name="response_length",
            value=float(agent_output.token_count),
        )

        # Hallucination rate (simple NLI heuristic)
        if reference_context:
            report.metrics["hallucination_rate"] = self._hallucination_rate(
                agent_output.response, reference_context
            )

        return report

    def compute_aggregate_metrics(
        self,
        case_reports: list[DeterministicMetricReport],
    ) -> dict[str, MetricResult]:
        """Compute aggregate metrics across all cases in a run."""
        aggregates: dict[str, MetricResult] = {}

        # Latency percentiles
        latencies = [
            r.metrics["latency_ms"].value for r in case_reports if "latency_ms" in r.metrics
        ]
        if latencies:
            arr = np.array(latencies)
            aggregates["latency_p50"] = MetricResult(
                name="latency_p50", value=float(np.percentile(arr, 50))
            )
            aggregates["latency_p95"] = MetricResult(
                name="latency_p95", value=float(np.percentile(arr, 95))
            )
            aggregates["latency_p99"] = MetricResult(
                name="latency_p99", value=float(np.percentile(arr, 99))
            )
            aggregates["latency_mean"] = MetricResult(
                name="latency_mean", value=float(np.mean(arr))
            )

        # Cost totals
        costs = [r.metrics["cost_usd"].value for r in case_reports if "cost_usd" in r.metrics]
        if costs:
            aggregates["total_cost_usd"] = MetricResult(name="total_cost_usd", value=sum(costs))
            aggregates["mean_cost_usd"] = MetricResult(
                name="mean_cost_usd",
                value=sum(costs) / len(costs),
            )

        # Step count distribution
        steps = [r.metrics["step_count"].value for r in case_reports if "step_count" in r.metrics]
        if steps:
            arr = np.array(steps)
            aggregates["step_count_mean"] = MetricResult(
                name="step_count_mean", value=float(np.mean(arr))
            )
            aggregates["step_count_std"] = MetricResult(
                name="step_count_std", value=float(np.std(arr))
            )

        # Tool call accuracy (mean across cases that have it)
        tool_accs = [
            r.metrics["tool_call_accuracy"].value
            for r in case_reports
            if "tool_call_accuracy" in r.metrics
        ]
        if tool_accs:
            aggregates["tool_call_accuracy_mean"] = MetricResult(
                name="tool_call_accuracy_mean",
                value=sum(tool_accs) / len(tool_accs),
                details={"n_cases": len(tool_accs)},
            )

        # Hallucination rate (mean)
        hall_rates = [
            r.metrics["hallucination_rate"].value
            for r in case_reports
            if "hallucination_rate" in r.metrics
        ]
        if hall_rates:
            aggregates["hallucination_rate_mean"] = MetricResult(
                name="hallucination_rate_mean",
                value=sum(hall_rates) / len(hall_rates),
                details={"n_cases": len(hall_rates)},
            )

        return aggregates

    @staticmethod
    def _tool_call_accuracy(
        actual: list[ToolCall],
        expected: list[ToolCall],
    ) -> MetricResult:
        """Compare actual tool calls against expected ones.

        Scoring:
        - Each expected tool call matched by name: +0.5
        - Each matched tool call with correct arguments: +0.5
        - Penalty for extra (unexpected) tool calls: -0.25 each
        - Final score clamped to [0, 1]

        This is deliberately lenient on argument matching: argument values
        must match, but extra arguments in the actual call are ignored.
        This handles agents that pass optional parameters.
        """
        if not expected:
            # No expected tools -- if agent called none, perfect; otherwise penalize
            if not actual:
                return MetricResult(name="tool_call_accuracy", value=1.0)
            return MetricResult(
                name="tool_call_accuracy",
                value=max(0.0, 1.0 - 0.25 * len(actual)),
                details={"unexpected_calls": len(actual)},
            )

        score = 0.0
        matched_indices: set[int] = set()
        match_details: list[dict[str, Any]] = []

        for exp in expected:
            best_match_idx = -1
            best_match_score = 0.0

            for i, act in enumerate(actual):
                if i in matched_indices:
                    continue
                if act.name == exp.name:
                    # Name match: 0.5 points
                    case_score = 0.5
                    # Check arguments
                    arg_match = all(act.arguments.get(k) == v for k, v in exp.arguments.items())
                    if arg_match:
                        case_score += 0.5

                    if case_score > best_match_score:
                        best_match_score = case_score
                        best_match_idx = i

            if best_match_idx >= 0:
                matched_indices.add(best_match_idx)
                score += best_match_score
                match_details.append(
                    {
                        "expected": exp.name,
                        "matched": True,
                        "score": best_match_score,
                    }
                )
            else:
                match_details.append(
                    {
                        "expected": exp.name,
                        "matched": False,
                        "score": 0.0,
                    }
                )

        # Penalty for unexpected tool calls
        extra_calls = len(actual) - len(matched_indices)
        penalty = 0.25 * extra_calls

        final = max(0.0, min(1.0, (score / len(expected)) - penalty))

        return MetricResult(
            name="tool_call_accuracy",
            value=round(final, 4),
            details={
                "matches": match_details,
                "extra_calls": extra_calls,
                "raw_score": score,
                "max_score": float(len(expected)),
            },
        )

    @staticmethod
    def _hallucination_rate(
        response: str,
        reference_context: list[str],
    ) -> MetricResult:
        """Estimate hallucination rate using simple sentence-level NLI heuristic.

        Algorithm:
        1. Split response into sentences
        2. Split each reference document into sentences
        3. For each response sentence containing a factual claim (has numbers,
           proper nouns, or specific assertions), check if any reference
           sentence has high token overlap (Jaccard similarity > threshold)
        4. Ungrounded claims / total claims = hallucination rate

        This is a HEURISTIC -- not a trained NLI model. It catches obvious
        hallucinations (agent invents a statistic not in context) but misses
        subtle paraphrases. For production, pair this with the LLM judge's
        groundedness dimension.
        """
        # Split into sentences (simple heuristic)
        response_sentences = [
            s.strip() for s in re.split(r"[.!?]+", response) if len(s.strip()) > 10
        ]

        if not response_sentences:
            return MetricResult(name="hallucination_rate", value=0.0)

        # Build reference sentence set
        ref_sentences: list[set[str]] = []
        for doc in reference_context:
            for s in re.split(r"[.!?]+", doc):
                s = s.strip()
                if len(s) > 5:
                    tokens = set(s.lower().split())
                    ref_sentences.append(tokens)

        # Check each response sentence for grounding
        claim_count = 0
        ungrounded_count = 0

        for sent in response_sentences:
            # Filter to sentences that look like factual claims
            has_number = bool(re.search(r"\d", sent))
            has_quote = '"' in sent or "'" in sent
            has_specific = has_number or has_quote or len(sent.split()) > 8

            if not has_specific:
                continue

            claim_count += 1
            sent_tokens = set(sent.lower().split())

            # Check Jaccard similarity against all reference sentences
            max_similarity = 0.0
            for ref_tokens in ref_sentences:
                if not ref_tokens or not sent_tokens:
                    continue
                intersection = len(sent_tokens & ref_tokens)
                union = len(sent_tokens | ref_tokens)
                similarity = intersection / union if union > 0 else 0.0
                max_similarity = max(max_similarity, similarity)

            if max_similarity < 0.3:  # Threshold for "grounded"
                ungrounded_count += 1

        rate = ungrounded_count / claim_count if claim_count > 0 else 0.0

        return MetricResult(
            name="hallucination_rate",
            value=round(rate, 4),
            details={
                "total_claims": claim_count,
                "ungrounded_claims": ungrounded_count,
                "total_sentences": len(response_sentences),
            },
        )

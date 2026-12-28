"""eval_framework/runner.py -- Evaluation orchestrator."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from eval_framework.dataset import DatasetVersion, EvalCase
from eval_framework.judge import JudgeResult, LLMJudge
from eval_framework.metrics import (
    AgentOutput,
    DeterministicMetricReport,
    DeterministicMetrics,
    MetricResult,
)
from eval_framework.statistics import RegressionReport, StatisticalAnalyzer

# Type alias for the agent callable
AgentCallable = Callable[[str], Awaitable[AgentOutput]]


@dataclass
class CaseResult:
    """Complete evaluation result for a single case."""

    case_id: str
    input: str
    agent_output: AgentOutput
    judge_result: Optional[JudgeResult]
    metric_report: DeterministicMetricReport
    error: Optional[str] = None


@dataclass
class EvalRun:
    """Complete evaluation run result."""

    run_id: str
    dataset_name: str
    dataset_version: str
    dataset_hash: str
    started_at: str
    completed_at: str
    case_results: list[CaseResult]
    aggregate_metrics: dict[str, MetricResult]
    dimension_scores: dict[str, list[float]]  # dim -> per-case scores
    saved_counts: Optional[tuple[int, int]] = None
    regression_report: Optional[RegressionReport] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class EvaluationRunner:
    """Runs an agent against a dataset and produces a scored report.

    Parallelization strategy: run eval cases in parallel (asyncio.gather with
    semaphore for concurrency control), but run judge evaluations sequentially
    per case (the judge needs the full case context). At 50 cases with
    concurrency=10, a full eval run takes ~2 minutes instead of ~10.
    """

    def __init__(
        self,
        judge: Optional[LLMJudge],
        metrics: DeterministicMetrics,
        analyzer: StatisticalAnalyzer,
        concurrency: int = 10,
        run_judge: bool = True,
        results_dir: str | Path = "eval_results",
    ) -> None:
        if run_judge and judge is None:
            raise ValueError("A judge is required unless run_judge=False")
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        self._judge = judge
        self._metrics = metrics
        self._analyzer = analyzer
        self._concurrency = concurrency
        self._run_judge = run_judge
        self._results_dir = Path(results_dir)
        self._results_dir.mkdir(parents=True, exist_ok=True)

    async def run(
        self,
        agent: AgentCallable,
        dataset: DatasetVersion,
        baseline_run_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> EvalRun:
        """Execute a full evaluation run.

        Steps:
        1. Generate a run ID
        2. Run agent against all cases in parallel (bounded concurrency)
        3. Score each result with deterministic metrics
        4. Optionally score with LLM judge
        5. Aggregate metrics
        6. If baseline provided, run regression detection
        7. Save results and return
        """
        run_id = self._generate_run_id(dataset)
        started_at = datetime.now(timezone.utc).isoformat()

        # Calibrate judge if we are running judge evaluations
        if self._run_judge:
            await self._judge.calibrate()

        # Run agent against all cases with bounded concurrency
        semaphore = asyncio.Semaphore(self._concurrency)
        case_results = await asyncio.gather(
            *(self._evaluate_case(agent, case, semaphore) for case in dataset.cases)
        )

        # Aggregate deterministic metrics
        metric_reports = [r.metric_report for r in case_results]
        aggregate_metrics = self._metrics.compute_aggregate_metrics(metric_reports)

        # Collect per-dimension scores for statistical analysis
        dimension_scores: dict[str, list[float]] = {}
        for result in case_results:
            if result.judge_result:
                for dim, score in result.judge_result.dimension_scores.items():
                    if dim not in dimension_scores:
                        dimension_scores[dim] = []
                    dimension_scores[dim].append(score.calibrated_score)

        completed_at = datetime.now(timezone.utc).isoformat()

        eval_run = EvalRun(
            run_id=run_id,
            dataset_name=dataset.name,
            dataset_version=dataset.version,
            dataset_hash=dataset.content_hash,
            started_at=started_at,
            completed_at=completed_at,
            case_results=case_results,
            aggregate_metrics=aggregate_metrics,
            dimension_scores=dimension_scores,
            metadata=metadata or {},
        )

        # Run regression detection if baseline provided
        if baseline_run_id:
            baseline_run = self._load_run(baseline_run_id)
            if baseline_run and baseline_run.dimension_scores:
                eval_run.regression_report = self._analyzer.detect_regression(
                    baseline_scores=baseline_run.dimension_scores,
                    candidate_scores=dimension_scores,
                )

        # Persist results
        self._save_run(eval_run)

        return eval_run

    async def _evaluate_case(
        self,
        agent: AgentCallable,
        case: EvalCase,
        semaphore: asyncio.Semaphore,
    ) -> CaseResult:
        """Evaluate a single case: call agent, compute metrics, run judge."""
        async with semaphore:
            try:
                # Call the agent under test
                agent_output = await agent(case.input)

                # Compute deterministic metrics
                metric_report = self._metrics.compute_case_metrics(
                    case_id=case.case_id,
                    agent_output=agent_output,
                    reference_context=case.reference_context,
                )

                # Run LLM judge if enabled
                judge_result = None
                if self._run_judge:
                    judge_result = await self._judge.evaluate(
                        case_id=case.case_id,
                        user_input=case.input,
                        agent_response=agent_output.response,
                        expected_output=case.expected_output,
                        reference_context=case.reference_context,
                    )

                return CaseResult(
                    case_id=case.case_id,
                    input=case.input,
                    agent_output=agent_output,
                    judge_result=judge_result,
                    metric_report=metric_report,
                )

            except Exception as exc:
                # Never let a single case failure kill the entire run
                return CaseResult(
                    case_id=case.case_id,
                    input=case.input,
                    agent_output=AgentOutput(response=""),
                    judge_result=None,
                    metric_report=DeterministicMetricReport(case_id=case.case_id),
                    error=str(exc),
                )

    def _save_run(self, run: EvalRun) -> Path:
        """Persist an evaluation run to disk as JSON."""
        run_path = self._results_dir / f"{run.run_id}.json"
        serializable = {
            "run_id": run.run_id,
            "dataset_name": run.dataset_name,
            "dataset_version": run.dataset_version,
            "dataset_hash": run.dataset_hash,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
            "aggregate_metrics": {
                k: {"name": v.name, "value": v.value, "details": v.details}
                for k, v in run.aggregate_metrics.items()
            },
            "dimension_scores": run.dimension_scores,
            "case_count": len(run.case_results),
            "error_count": sum(1 for r in run.case_results if r.error),
            "metadata": run.metadata,
        }
        if run.regression_report:
            serializable["regression"] = {
                "has_regression": run.regression_report.has_regression,
                "regression_dimensions": run.regression_report.regression_dimensions,
                "summary": run.regression_report.summary,
            }

        with open(run_path, "w") as f:
            json.dump(serializable, f, indent=2)
        return run_path

    def _load_run(self, run_id: str) -> Optional[EvalRun]:
        """Load a previous run's dimension scores for comparison."""
        run_path = self._results_dir / f"{run_id}.json"
        if not run_path.exists():
            return None

        with open(run_path) as f:
            data = json.load(f)

        # Reconstruct a minimal EvalRun with dimension scores
        return EvalRun(
            run_id=data["run_id"],
            dataset_name=data["dataset_name"],
            dataset_version=data["dataset_version"],
            dataset_hash=data.get("dataset_hash", ""),
            started_at=data["started_at"],
            completed_at=data["completed_at"],
            case_results=[],
            aggregate_metrics={},
            dimension_scores=data.get("dimension_scores", {}),
        )

    @staticmethod
    def _generate_run_id(dataset: DatasetVersion) -> str:
        """Include a nonce so simultaneous runs do not overwrite each other."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        from uuid import uuid4

        content = f"{dataset.name}-{dataset.version}-{uuid4()}"
        short_hash = hashlib.sha256(content.encode()).hexdigest()[:8]
        return f"run-{timestamp}-{short_hash}"

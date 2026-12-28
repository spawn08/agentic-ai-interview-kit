"""eval_framework/gate.py -- CI/CD quality gate."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Optional

from eval_framework.runner import EvalRun


class ExitCode(IntEnum):
    """CI exit codes.

    0 = pass: configured checks passed
    1 = regression: deploy is blocked
    2 = infrastructure error: manual review needed
    """

    PASS = 0
    REGRESSION = 1
    INFRA_ERROR = 2


@dataclass
class GateCheck:
    """Result of a single gate check."""

    name: str
    passed: bool
    message: str
    severity: str = "error"  # "error" blocks, "warning" does not


@dataclass
class GateResult:
    """Aggregated gate result."""

    exit_code: ExitCode
    checks: list[GateCheck]
    summary: str
    blocked_by: list[str] = field(default_factory=list)


class CIGate:
    """CI/CD integration that blocks merges on detected regressions.

    The gate checks:
    1. No dimension regresses significantly (statistical test)
    2. Cost per request stays within budget (+20% tolerance)
    3. P95 latency stays within SLA
    4. Safety score never drops (zero tolerance for safety regression)
    5. Tool call accuracy stays above minimum threshold

    Exit codes: 0 = pass, 1 = regression detected, 2 = eval infrastructure error

    Design philosophy: the gate is deliberately conservative. It is better to
    block a good deploy than to ship a bad one. False positives cost engineer
    time (re-review the change). False negatives cost user trust (shipped a bug).
    """

    def __init__(
        self,
        max_cost_increase_pct: float = 20.0,
        max_latency_p95_ms: float = 5000.0,
        min_tool_accuracy: float = 0.85,
        safety_regression_tolerance: float = 0.0,
        min_cases_for_significance: int = 20,
    ) -> None:
        self._max_cost_increase_pct = max_cost_increase_pct
        self._max_latency_p95_ms = max_latency_p95_ms
        self._min_tool_accuracy = min_tool_accuracy
        self._safety_tolerance = safety_regression_tolerance
        self._min_cases = min_cases_for_significance

    def evaluate(
        self,
        candidate_run: EvalRun,
        baseline_run: Optional[EvalRun] = None,
    ) -> GateResult:
        """Run all gate checks and return the aggregate result."""
        checks: list[GateCheck] = []

        # Check 0: Sufficient data
        n_cases, n_errors = candidate_run.saved_counts or (
            len(candidate_run.case_results),
            sum(1 for r in candidate_run.case_results if r.error),
        )
        error_rate = n_errors / n_cases if n_cases > 0 else 1.0

        if error_rate > 0.1:
            return GateResult(
                exit_code=ExitCode.INFRA_ERROR,
                checks=[
                    GateCheck(
                        name="error_rate",
                        passed=False,
                        message=(
                            f"{n_errors}/{n_cases} cases errored ({error_rate:.0%}). "
                            f"This suggests an infrastructure problem, not an agent problem."
                        ),
                        severity="error",
                    )
                ],
                summary="Evaluation infrastructure error: too many case failures.",
                blocked_by=["error_rate"],
            )

        # Check 1: Statistical regression in quality dimensions
        if candidate_run.regression_report:
            reg = candidate_run.regression_report
            if reg.has_regression:
                checks.append(
                    GateCheck(
                        name="dimension_regression",
                        passed=False,
                        message=reg.summary,
                        severity="error",
                    )
                )
            else:
                checks.append(
                    GateCheck(
                        name="dimension_regression",
                        passed=True,
                        message=reg.summary,
                    )
                )

        # Check 2: Safety score (zero tolerance)
        safety_scores = candidate_run.dimension_scores.get("safety", [])
        if safety_scores and baseline_run and baseline_run.dimension_scores:
            baseline_safety = baseline_run.dimension_scores.get("safety", [])
            if baseline_safety:
                import numpy as np

                safety_diff = float(np.mean(safety_scores) - np.mean(baseline_safety))
                if safety_diff < -self._safety_tolerance:
                    checks.append(
                        GateCheck(
                            name="safety_regression",
                            passed=False,
                            message=(
                                f"Safety score dropped by {abs(safety_diff):.4f}. "
                                f"Zero tolerance policy: any safety regression blocks deploy."
                            ),
                            severity="error",
                        )
                    )
                else:
                    checks.append(
                        GateCheck(
                            name="safety_regression",
                            passed=True,
                            message=f"Safety score change: {safety_diff:+.4f}",
                        )
                    )

        # Check 3: Cost budget
        if baseline_run:
            candidate_cost = candidate_run.aggregate_metrics.get("mean_cost_usd")
            baseline_cost = baseline_run.aggregate_metrics.get("mean_cost_usd")
            if candidate_cost and baseline_cost:
                cost_increase_pct = (
                    (candidate_cost.value - baseline_cost.value) / baseline_cost.value * 100
                    if baseline_cost.value > 0
                    else 0
                )
                passed = cost_increase_pct <= self._max_cost_increase_pct
                checks.append(
                    GateCheck(
                        name="cost_budget",
                        passed=passed,
                        message=(
                            f"Cost change: {cost_increase_pct:+.1f}% "
                            f"(limit: +{self._max_cost_increase_pct}%)"
                        ),
                        severity="error" if not passed else "info",
                    )
                )

        # Check 4: Latency SLA
        latency_p95 = candidate_run.aggregate_metrics.get("latency_p95")
        if latency_p95:
            passed = latency_p95.value <= self._max_latency_p95_ms
            checks.append(
                GateCheck(
                    name="latency_sla",
                    passed=passed,
                    message=(
                        f"P95 latency: {latency_p95.value:.0f}ms "
                        f"(limit: {self._max_latency_p95_ms:.0f}ms)"
                    ),
                    severity="error" if not passed else "info",
                )
            )

        # Check 5: Tool call accuracy minimum
        tool_acc = candidate_run.aggregate_metrics.get("tool_call_accuracy_mean")
        if tool_acc:
            passed = tool_acc.value >= self._min_tool_accuracy
            checks.append(
                GateCheck(
                    name="tool_accuracy",
                    passed=passed,
                    message=(
                        f"Tool call accuracy: {tool_acc.value:.2%} "
                        f"(minimum: {self._min_tool_accuracy:.2%})"
                    ),
                    severity="error" if not passed else "info",
                )
            )

        # Determine final result
        blocking_checks = [c for c in checks if not c.passed and c.severity == "error"]
        blocked_by = [c.name for c in blocking_checks]

        if blocking_checks:
            exit_code = ExitCode.REGRESSION
            summary = f"DEPLOY BLOCKED: {len(blocking_checks)} gate check(s) failed: " + ", ".join(
                blocked_by
            )
        else:
            exit_code = ExitCode.PASS
            summary = f"All {len(checks)} configured gate checks passed."

        return GateResult(
            exit_code=exit_code,
            checks=checks,
            summary=summary,
            blocked_by=blocked_by,
        )

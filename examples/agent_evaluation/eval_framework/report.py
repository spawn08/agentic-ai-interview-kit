"""eval_framework/report.py -- Markdown report generator."""

from __future__ import annotations

from typing import Optional

from eval_framework.gate import GateResult
from eval_framework.runner import EvalRun


class ReportGenerator:
    """Generate a markdown evaluation report.

    The report is designed to be:
    1. Scannable: the TL;DR is at the top (pass/fail, which dimensions changed)
    2. Debuggable: worst-performing cases are listed with their judge rationales
    3. Archivable: includes all numbers needed to reproduce the analysis
    """

    def generate(
        self,
        run: EvalRun,
        gate_result: Optional[GateResult] = None,
    ) -> str:
        """Generate the full markdown report."""
        sections: list[str] = []

        # Header
        sections.append(f"# Evaluation Report: {run.run_id}\n")
        sections.append(f"**Dataset:** {run.dataset_name} v{run.dataset_version}")
        sections.append(f"**Content hash:** `{run.dataset_hash}`")
        sections.append(f"**Started:** {run.started_at}")
        sections.append(f"**Completed:** {run.completed_at}")
        sections.append(
            f"**Cases:** {len(run.case_results)} "
            f"({sum(1 for r in run.case_results if r.error)} errors)\n"
        )

        # Gate result (TL;DR)
        if gate_result:
            status = "PASS" if gate_result.exit_code == 0 else "FAIL"
            sections.append(f"## Gate Result: {status}\n")
            sections.append(f"{gate_result.summary}\n")
            sections.append("| Check | Status | Details |")
            sections.append("|-------|--------|---------|")
            for check in gate_result.checks:
                icon = "Pass" if check.passed else "FAIL"
                sections.append(f"| {check.name} | {icon} | {check.message} |")
            sections.append("")

        # Dimension scores
        if run.dimension_scores:
            sections.append("## Quality Dimensions\n")
            sections.append("| Dimension | Mean Score | Std Dev | N Cases |")
            sections.append("|-----------|-----------|---------|---------|")
            for dim, scores in sorted(run.dimension_scores.items()):
                import numpy as np

                arr = np.array(scores)
                sections.append(f"| {dim} | {np.mean(arr):.4f} | {np.std(arr):.4f} | {len(arr)} |")
            sections.append("")

        # Regression analysis
        if run.regression_report:
            sections.append("## Regression Analysis\n")
            sections.append(run.regression_report.summary + "\n")
            sections.append(
                "| Dimension | Baseline | Candidate | Diff | CI (95%) | Significant | Effect Size |"
            )
            sections.append(
                "|-----------|----------|-----------|------|----------|-------------|-------------|"
            )
            for dim, comp in sorted(run.regression_report.comparisons.items()):
                sig = "Yes" if comp.is_significant else "No"
                sections.append(
                    f"| {dim} | {comp.baseline_mean:.4f} | "
                    f"{comp.candidate_mean:.4f} | {comp.mean_diff:+.4f} | "
                    f"[{comp.ci_lower:+.4f}, {comp.ci_upper:+.4f}] | "
                    f"{sig} | {comp.effect_size:+.4f} ({comp.effect_magnitude}) |"
                )
            sections.append("")

        # Aggregate metrics
        if run.aggregate_metrics:
            sections.append("## Operational Metrics\n")
            sections.append("| Metric | Value |")
            sections.append("|--------|-------|")
            for name, metric in sorted(run.aggregate_metrics.items()):
                if "cost" in name:
                    sections.append(f"| {name} | ${metric.value:.4f} |")
                elif "latency" in name:
                    sections.append(f"| {name} | {metric.value:.0f}ms |")
                else:
                    sections.append(f"| {name} | {metric.value:.4f} |")
            sections.append("")

        # Worst performing cases (for debugging)
        sections.append("## Worst Performing Cases\n")
        scored_cases = [r for r in run.case_results if r.judge_result and not r.error]
        scored_cases.sort(key=lambda r: r.judge_result.aggregate_score)

        for case in scored_cases[:5]:
            jr = case.judge_result
            sections.append(f"### Case `{case.case_id}` (aggregate: {jr.aggregate_score:.4f})\n")
            sections.append(f"**Input:** {case.input[:200]}\n")
            sections.append(f"**Response:** {case.agent_output.response[:200]}...\n")
            for dim, score in jr.dimension_scores.items():
                sections.append(f"- **{dim}:** {score.calibrated_score:.2f} -- {score.rationale}")
            sections.append("")

        # Error cases
        error_cases = [r for r in run.case_results if r.error]
        if error_cases:
            sections.append("## Error Cases\n")
            for case in error_cases[:10]:
                sections.append(f"- `{case.case_id}`: {case.error}")
            sections.append("")

        return "\n".join(sections)

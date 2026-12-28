"""eval_framework/__main__.py -- CLI entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from eval_framework.dataset import DatasetManager
from eval_framework.gate import CIGate, ExitCode
from eval_framework.judge import LLMJudge
from eval_framework.metrics import DeterministicMetrics
from eval_framework.report import ReportGenerator
from eval_framework.runner import EvalRun, EvaluationRunner
from eval_framework.statistics import StatisticalAnalyzer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval_framework",
        description="Agent Evaluation & Testing Framework",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- run ---
    run_parser = subparsers.add_parser("run", help="Run evaluation")
    run_parser.add_argument(
        "--agent", required=True, help="Agent module exposing run (e.g., fixture_agent)"
    )
    run_parser.add_argument("--dataset", required=True, help="Dataset name")
    run_parser.add_argument("--version", required=True, help="Dataset version")
    run_parser.add_argument("--baseline", default=None, help="Baseline run ID for comparison")
    run_parser.add_argument("--concurrency", type=int, default=10, help="Max parallel evaluations")
    run_parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Skip LLM judge (deterministic metrics only)",
    )
    run_parser.add_argument("--output", default=None, help="Output report path (.md)")

    # --- compare ---
    cmp_parser = subparsers.add_parser("compare", help="Compare two existing runs")
    cmp_parser.add_argument("--baseline", required=True, help="Baseline run ID")
    cmp_parser.add_argument("--candidate", required=True, help="Candidate run ID")
    cmp_parser.add_argument("--output", default=None, help="Output report path (.md)")

    # --- gate ---
    gate_parser = subparsers.add_parser("gate", help="CI quality gate check")
    gate_parser.add_argument("--candidate", required=True, help="Candidate run ID")
    gate_parser.add_argument("--baseline", required=True, help="Baseline run ID")
    gate_parser.add_argument(
        "--max-cost-increase",
        type=float,
        default=20.0,
        help="Max cost increase percent",
    )
    gate_parser.add_argument(
        "--max-latency-p95",
        type=float,
        default=5000.0,
        help="Max P95 latency in ms",
    )
    gate_parser.add_argument(
        "--min-tool-accuracy",
        type=float,
        default=0.85,
        help="Minimum tool call accuracy",
    )

    return parser


def cmd_run(args: argparse.Namespace) -> int:
    """Execute a full evaluation run."""
    dataset_mgr = DatasetManager()
    dataset = dataset_mgr.load(args.dataset, args.version)
    print(f"Loaded dataset: {dataset.name} v{dataset.version} ({len(dataset.cases)} cases)")

    judge = None if args.skip_judge else LLMJudge()
    metrics = DeterministicMetrics()
    analyzer = StatisticalAnalyzer()
    runner = EvaluationRunner(
        judge=judge,
        metrics=metrics,
        analyzer=analyzer,
        concurrency=args.concurrency,
        run_judge=not args.skip_judge,
    )

    # Load the agent callable (dynamic import)
    agent = _load_agent(args.agent)

    # Run evaluation
    eval_run = asyncio.run(
        runner.run(
            agent=agent,
            dataset=dataset,
            baseline_run_id=args.baseline,
        )
    )

    print(f"Evaluation complete: {eval_run.run_id}")
    print(f"  Cases: {len(eval_run.case_results)}")
    print(f"  Errors: {sum(1 for r in eval_run.case_results if r.error)}")

    # Generate report
    gate = CIGate()
    gate_result = gate.evaluate(eval_run)
    report_gen = ReportGenerator()
    report = report_gen.generate(eval_run, gate_result)

    if args.output:
        Path(args.output).write_text(report)
        print(f"  Report: {args.output}")
    else:
        print(report)

    return gate_result.exit_code


def cmd_compare(args: argparse.Namespace) -> int:
    """Compare two existing runs."""
    results_dir = Path("eval_results")
    analyzer = StatisticalAnalyzer()

    baseline_data = _load_run_data(results_dir / f"{args.baseline}.json")
    candidate_data = _load_run_data(results_dir / f"{args.candidate}.json")

    if not baseline_data or not candidate_data:
        print("Error: could not load one or both runs.", file=sys.stderr)
        return ExitCode.INFRA_ERROR

    regression_report = analyzer.detect_regression(
        baseline_scores=baseline_data.get("dimension_scores", {}),
        candidate_scores=candidate_data.get("dimension_scores", {}),
    )

    print(f"Comparing {args.baseline} vs {args.candidate}")
    print(f"\n{regression_report.summary}\n")

    for dim, comp in sorted(regression_report.comparisons.items()):
        sig_marker = " ***" if comp.is_significant else ""
        print(
            f"  {dim:15s}: {comp.baseline_mean:.4f} -> "
            f"{comp.candidate_mean:.4f} ({comp.mean_diff:+.4f}) "
            f"[{comp.ci_lower:+.4f}, {comp.ci_upper:+.4f}] "
            f"d={comp.effect_size:+.4f}{sig_marker}"
        )

    return ExitCode.PASS


def cmd_gate(args: argparse.Namespace) -> int:
    """Run CI quality gate."""
    results_dir = Path("eval_results")

    candidate_data = _load_run_data(results_dir / f"{args.candidate}.json")
    baseline_data = _load_run_data(results_dir / f"{args.baseline}.json")

    if not candidate_data or not baseline_data:
        print("Error: could not load run data.", file=sys.stderr)
        return ExitCode.INFRA_ERROR

    if (
        not baseline_data.get("dataset_hash")
        or baseline_data["dataset_hash"] != candidate_data.get("dataset_hash")
        or baseline_data["dimension_scores"].keys() != candidate_data["dimension_scores"].keys()
    ):
        print("Incompatible datasets or judge dimensions", file=sys.stderr)
        return ExitCode.INFRA_ERROR

    candidate_run = _data_to_eval_run(candidate_data)
    baseline_run = _data_to_eval_run(baseline_data)

    # Run regression detection
    analyzer = StatisticalAnalyzer()
    regression = analyzer.detect_regression(
        baseline_scores=baseline_data.get("dimension_scores", {}),
        candidate_scores=candidate_data.get("dimension_scores", {}),
    )
    candidate_run.regression_report = regression

    gate = CIGate(
        max_cost_increase_pct=args.max_cost_increase,
        max_latency_p95_ms=args.max_latency_p95,
        min_tool_accuracy=args.min_tool_accuracy,
    )
    result = gate.evaluate(candidate_run, baseline_run)

    print(result.summary)
    for check in result.checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"  [{status}] {check.name}: {check.message}")

    return result.exit_code


def _load_agent(module_path: str):
    """Dynamically import an agent callable from a module path.

    Expected: the module exposes an async function `run(input: str) -> AgentOutput`
    """
    import importlib

    module = importlib.import_module(module_path)
    if not hasattr(module, "run"):
        raise AttributeError(f"Agent module {module_path} must expose an async `run` function")
    return module.run


def _load_run_data(path: Path) -> dict | None:
    """Load a run JSON file."""
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def _data_to_eval_run(data: dict) -> EvalRun:
    """Convert raw JSON data to a minimal EvalRun for gate checks."""
    from eval_framework.metrics import MetricResult

    aggregate = {}
    for k, v in data.get("aggregate_metrics", {}).items():
        aggregate[k] = MetricResult(
            name=v.get("name", k),
            value=v.get("value", 0),
            details=v.get("details", {}),
        )

    return EvalRun(
        run_id=data["run_id"],
        dataset_name=data["dataset_name"],
        dataset_version=data["dataset_version"],
        dataset_hash=data.get("dataset_hash", ""),
        started_at=data["started_at"],
        completed_at=data["completed_at"],
        case_results=[],
        aggregate_metrics=aggregate,
        saved_counts=(data["case_count"], data["error_count"]),
        dimension_scores=data.get("dimension_scores", {}),
    )


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    handlers = {
        "run": cmd_run,
        "compare": cmd_compare,
        "gate": cmd_gate,
    }

    exit_code = handlers[args.command](args)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import textwrap

from .application import DataPipelineAgent
from .config import OUTPUT_DIR
from .fixtures import create_sample_db


def main() -> None:
    parser = argparse.ArgumentParser(description="Data Pipeline Agent")
    parser.add_argument("--setup", action="store_true", help="Create sample database")
    parser.add_argument("--question", "-q", type=str, help="Ask a question about the data")
    args = parser.parse_args()

    if args.setup:
        create_sample_db()
        return

    if not args.question:
        parser.print_help()
        return

    agent = DataPipelineAgent()
    print(f"\nQuestion: {args.question}\n")

    answer = agent.ask(args.question)

    # Print each pipeline step
    for step in answer.steps:
        print(f"  [{step}]")

    print(f"\nSQL:\n  {answer.sql}\n")
    print(f"Rows returned: {answer.row_count}")

    if answer.analysis:
        print(f"\nAnalysis:\n{textwrap.indent(answer.analysis, '  ')}")

    print(f"\nAnswer:\n{textwrap.indent(answer.final_answer, '  ')}")

    # Save chart if generated
    if answer.chart_html:
        OUTPUT_DIR.mkdir(exist_ok=True)
        chart_path = OUTPUT_DIR / "chart.html"
        chart_path.write_bytes(answer.chart_html)
        print(f"\nChart saved to: {chart_path}")
    elif answer.chart_description:
        print(f"\n{answer.chart_description}")

    if any("FAILED:" in step for step in answer.steps):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

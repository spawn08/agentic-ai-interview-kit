"""research_agent.py -- Entry point for the deep research agent."""

from __future__ import annotations

import asyncio
import logging
import sys

from dotenv import load_dotenv

load_dotenv()

from graph import build_research_agent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def run_research(
    question: str,
    max_iterations: int = 3,
    token_budget: int = 100000,
) -> str:
    """Execute a full research task and return the final report.

    Args:
        question: The research question to investigate.
        max_iterations: Maximum number of deepening iterations.
        token_budget: Estimated token target across the entire task.

    Returns:
        The final research report as a string.
    """
    app = build_research_agent()
    config = {"configurable": {"thread_id": f"research-{hash(question)}"}}

    initial_state = {
        "research_question": question,
        "max_iterations": max_iterations,
        "token_budget": token_budget,
    }

    print(f"\nResearch Question: {question}")
    print("=" * 70)

    final_state = {}
    async for step in app.astream(initial_state, config=config, stream_mode="updates"):
        node_name = list(step.keys())[0]
        node_output = step[node_name]

        # Progress reporting
        if node_name == "planner":
            plan = node_output.get("research_plan", [])
            print(f"\n[Planning] {len(plan)} sub-questions identified:")
            for q in plan:
                print(f"  - {q}")
        elif node_name == "searcher":
            sources = node_output.get("sources", [])
            print(f"\n[Searching] {len(sources)} total sources found")
        elif node_name == "extractor":
            findings = node_output.get("findings", [])
            print(f"\n[Extracting] {len(findings)} total findings")
        elif node_name == "synthesizer":
            synthesis = node_output.get("synthesis", "")
            print(f"\n[Synthesizing] Draft generated ({len(synthesis)} chars)")
        elif node_name == "gap_analyzer":
            gaps = node_output.get("gaps", [])
            tokens = node_output.get("tokens_used", 0)
            if gaps:
                print(f"\n[Gap Analysis] {len(gaps)} gaps found")
                for g in gaps:
                    print(f"  - {g}")
            else:
                print("\n[Gap Analysis] Research sufficient, generating report...")
            print(f"  Estimated tokens: {tokens}")
        elif node_name == "report_writer":
            print("\n[Report] Final report generated")

        final_state = node_output

    report = final_state.get("final_report", "No report generated.")
    return report


async def main() -> None:
    """Run the research agent with a sample question."""
    question = "What are the latest advances in mechanistic interpretability of LLMs?"

    if len(sys.argv) > 1:
        question = " ".join(sys.argv[1:])

    report = await run_research(question, max_iterations=3, token_budget=100000)

    print("\n" + "=" * 70)
    print("FINAL RESEARCH REPORT")
    print("=" * 70)
    print(report)


if __name__ == "__main__":
    asyncio.run(main())

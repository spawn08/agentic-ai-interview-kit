"""graph.py -- Build and compile the research agent graph."""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from state import ResearchState


def should_continue(state: ResearchState) -> str:
    """Decide whether to deepen research or write the final report.

    Continues research if ALL of the following are true:
      - There are identified knowledge gaps
      - The iteration count has not reached the maximum
      - The token budget has not been exhausted (80% threshold)

    Otherwise, proceeds to report generation.
    """
    budget_remaining = state.tokens_used < (state.token_budget * 0.8)
    iterations_remaining = state.iteration < state.max_iterations
    has_gaps = len(state.gaps) > 0

    if has_gaps and iterations_remaining and budget_remaining:
        return "deepen"
    return "report"


def build_research_agent(checkpointer=None):
    """Construct and compile the deep research agent graph.

    Args:
        checkpointer: State persistence backend. Defaults to MemorySaver.

    Returns:
        A compiled LangGraph application.
    """
    from nodes import (
        extractor,
        gap_analyzer,
        planner,
        report_writer,
        searcher,
        synthesizer,
    )

    if checkpointer is None:
        checkpointer = MemorySaver()

    graph = StateGraph(ResearchState)

    # -- Nodes --
    graph.add_node("planner", planner)
    graph.add_node("searcher", searcher)
    graph.add_node("extractor", extractor)
    graph.add_node("synthesizer", synthesizer)
    graph.add_node("gap_analyzer", gap_analyzer)
    graph.add_node("report_writer", report_writer)

    # -- Linear edges --
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "searcher")
    graph.add_edge("searcher", "extractor")
    graph.add_edge("extractor", "synthesizer")
    graph.add_edge("synthesizer", "gap_analyzer")

    # -- Conditional edge: loop or finalize --
    graph.add_conditional_edges(
        "gap_analyzer",
        should_continue,
        {"deepen": "planner", "report": "report_writer"},
    )

    graph.add_edge("report_writer", END)

    return graph.compile(checkpointer=checkpointer)

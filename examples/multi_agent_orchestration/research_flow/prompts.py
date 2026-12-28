from __future__ import annotations

from .contracts import Document, ResearchRequest


def planning_prompt(request: ResearchRequest) -> str:
    """Build the planning prompt for the research question."""
    return (
        f"You are a research planning agent. Given the following question, "
        f"create a research plan.\n\n"
        f"Question: {request.question}\n\n"
        f"Available sources: {', '.join(request.sources)}\n"
        f"Budget: ${request.budget_usd:.2f}\n"
        f"Max iterations: {request.max_iterations}\n\n"
        f"Output a JSON object with:\n"
        f"- sub_questions: list of 3-5 specific sub-questions to research\n"
        f"- strategy: a brief description of the research approach\n\n"
        f"Output ONLY valid JSON, no markdown fences."
    )


def synthesis_prompt(documents: list[Document]) -> str:
    """Build the synthesis prompt from retrieved documents."""
    doc_texts = "\n\n".join(
        f"[Source: {doc.source}, Relevance: {doc.relevance_score:.2f}]\n{doc.content}"
        for doc in documents
    )
    return (
        f"You are a research synthesis agent. Analyze the following sources "
        f"and produce a synthesis.\n\n"
        f"Sources:\n{doc_texts}\n\n"
        f"Output a JSON object with:\n"
        f"- content: synthesized findings (2-3 paragraphs)\n"
        f"- confidence: float 0.0-1.0 indicating how well the sources answer "
        f"the research question\n"
        f"- gaps: list of remaining knowledge gaps that need further research\n\n"
        f"Output ONLY valid JSON, no markdown fences."
    )


def report_prompt(synthesis_content: str, question: str) -> str:
    """Build the final report generation prompt."""
    return (
        f"You are a report generation agent. Write a comprehensive research "
        f"report based on the synthesis below.\n\n"
        f"Original Question: {question}\n\n"
        f"Synthesis:\n{synthesis_content}\n\n"
        f"Write a well-structured report with:\n"
        f"- Executive summary\n"
        f"- Key findings\n"
        f"- Analysis\n"
        f"- Recommendations\n"
        f"- Limitations and areas for further research\n\n"
        f"Use a professional tone. Be specific and cite sources where possible."
    )


# ---------------------------------------------------------------------------

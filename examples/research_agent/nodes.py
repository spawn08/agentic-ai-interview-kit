"""nodes.py -- All graph nodes for the deep research agent."""

from __future__ import annotations

import logging
import os
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from state import Finding, ResearchState, Source
from tools import academic_search, web_search

MODEL = os.environ["AGENT_MODEL"]

logger = logging.getLogger(__name__)

llm = ChatOpenAI(model=MODEL, temperature=0.0)
creative_llm = ChatOpenAI(model=MODEL, temperature=0.3)


# -- Structured output schemas --


class ResearchPlan(BaseModel):
    """Structured output for the research planner."""

    sub_questions: list[str] = Field(description="List of specific sub-questions to investigate.")


class ExtractedFindings(BaseModel):
    """Structured output for the extractor."""

    findings: list[Finding]


class GapAnalysis(BaseModel):
    """Structured output for the gap analyzer."""

    gaps: list[str] = Field(description="Knowledge gaps that need further investigation.")
    is_sufficient: bool = Field(
        description="Whether the current research is sufficient for a quality report."
    )


# -- Nodes --


async def planner(state: ResearchState) -> dict[str, Any]:
    """Decompose the research question into specific sub-questions.

    On the first iteration, creates a fresh research plan. On subsequent
    iterations, generates targeted sub-questions to fill identified gaps.
    """
    logger.info("Planning iteration %d for: %s", state.iteration, state.research_question[:80])

    if state.iteration == 0:
        prompt = (
            "You are a research planner. Decompose the following research question "
            "into 3-5 specific, searchable sub-questions. Each sub-question should "
            "target a distinct aspect of the topic. Return them ordered by priority "
            "(most critical first).\n\n"
            f"Research question: {state.research_question}"
        )
    else:
        prompt = (
            "You are a research planner performing iterative deepening. The following "
            "knowledge gaps were identified in the previous research iteration. "
            "Generate 2-3 targeted sub-questions to fill these gaps.\n\n"
            f"Original question: {state.research_question}\n\n"
            f"Knowledge gaps:\n" + "\n".join(f"- {g}" for g in state.gaps) + "\n\n"
            f"Existing findings ({len(state.findings)} total):\n"
            + "\n".join(f"- {f.claim}" for f in state.findings[:10])
        )

    structured_llm = llm.with_structured_output(ResearchPlan)
    plan = await structured_llm.ainvoke(
        [
            SystemMessage(content="You are a meticulous research planner."),
            HumanMessage(content=prompt),
        ]
    )

    new_plan = plan.sub_questions[: 5 if state.iteration == 0 else 3]
    logger.info("Generated %d sub-questions", len(new_plan))

    return {
        "research_plan": new_plan,
        "iteration": state.iteration + 1,
        "tokens_used": state.tokens_used + 500,  # Estimate for planning call
    }


async def searcher(state: ResearchState) -> dict[str, Any]:
    """Search web and academic sources for each sub-question.

    Deduplicates results against previously seen URLs to avoid
    reprocessing sources from earlier iterations.
    """
    logger.info("Searching for %d sub-questions", len(state.research_plan))

    new_sources: list[Source] = []
    seen = set(state.seen_urls)
    tokens_estimate = 0

    for sub_question in state.research_plan:
        results = await web_search(sub_question, max_results=4)
        results.extend(await academic_search(sub_question, max_results=2))
        for result in results:
            url = (result.get("url") or "").strip()
            content = (result.get("content") or "").strip()
            if not url.startswith(("https://", "http://")) or url in seen or not content:
                continue
            seen.add(url)
            new_sources.append(Source(url=url, title=result.get("title") or "", content=content))
            tokens_estimate += len(content) // 4

    logger.info("Found %d new sources (total seen: %d)", len(new_sources), len(seen))

    return {
        "batch_start": len(state.sources),
        "sources": state.sources + new_sources,
        "seen_urls": seen,
        "tokens_used": state.tokens_used + tokens_estimate,
    }


async def extractor(state: ResearchState) -> dict[str, Any]:
    """Extract key findings from search results with source attribution.

    Processes the most recent batch of sources (from the current iteration)
    and produces structured findings, each linked to its supporting citations.
    """
    # Only process sources added in this iteration
    batch = state.sources[state.batch_start :]
    allowed = {source.url for source in batch}
    sources_text = ""
    for i, source in enumerate(batch, state.batch_start + 1):
        sources_text += (
            f"\n[Source {i}] {source.title}\nURL: {source.url}\n{source.content[:2000]}\n"
        )

    if not sources_text.strip():
        logger.warning("No source content available for extraction")
        return {"findings": state.findings}

    prompt = (
        "You are a research analyst. Extract key findings from the following sources. "
        "For each finding, provide:\n"
        "- claim: a specific factual claim or insight\n"
        "- evidence: the supporting evidence from the source text\n"
        "- citations: a list of source URLs that support this claim\n"
        "- confidence: a float 0-1 indicating how well-supported the claim is\n\n"
        "Focus on claims that are directly relevant to the research question.\n"
        "Avoid duplicating findings that already exist.\n\n"
        f"Research question: {state.research_question}\n\n"
        f"Existing findings to avoid duplicating:\n"
        + "\n".join(f"- {f.claim}" for f in state.findings[:10])
        + "\n\n"
        f"Sources:\n{sources_text}"
    )

    structured_llm = llm.with_structured_output(ExtractedFindings)
    try:
        extraction = await structured_llm.ainvoke(
            [
                SystemMessage(
                    content="You are a precise research analyst. Extract only well-supported findings."
                ),
                HumanMessage(content=prompt),
            ]
        )

        new_findings = [
            f
            for f in extraction.findings
            if f.claim.strip()
            and f.evidence.strip()
            and f.citations
            and set(f.citations) <= allowed
        ]

        logger.info("Extracted %d new findings", len(new_findings))
        token_cost = len(sources_text) // 4 + 500
        return {
            "findings": state.findings + new_findings,
            "tokens_used": state.tokens_used + token_cost,
        }
    except Exception as exc:
        logger.error("Extraction failed: %s", exc)
        return {"findings": state.findings, "tokens_used": state.tokens_used + 200}


async def synthesizer(state: ResearchState) -> dict[str, Any]:
    """Combine all findings into a coherent synthesis draft.

    Merges findings from all iterations into a single narrative,
    preserving citation links and noting areas of disagreement.
    """
    logger.info("Synthesizing %d findings", len(state.findings))

    if not state.findings:
        return {"synthesis": "No supported findings yet."}
    ref_ids = {s.url: i for i, s in enumerate(state.sources, 1)}
    findings_text = ""
    for finding in state.findings:
        citations_str = " ".join(f"[{ref_ids[u]}]" for u in finding.citations)
        findings_text += (
            f"\n- {finding.claim}\n"
            f"   Evidence: {finding.evidence[:300]}\n"
            f"   Sources: {citations_str}\n"
            f"   Confidence: {finding.confidence:.1f}\n"
        )

    prompt = (
        "You are a research synthesizer. Combine the following findings into a "
        "coherent synthesis. Group related findings by theme. Note any contradictions "
        "between sources. Preserve inline citation references using [N] notation where "
        "N is the source number shown under Sources.\n\n"
        f"Research question: {state.research_question}\n\n"
        f"Findings:\n{findings_text}"
    )

    response = await creative_llm.ainvoke(
        [
            SystemMessage(
                content="You are an expert research synthesizer. Write clearly and cite sources."
            ),
            HumanMessage(content=prompt),
        ]
    )

    token_cost = len(findings_text) // 4 + len(response.content) // 4
    logger.info("Synthesis draft generated (%d characters)", len(response.content))

    return {
        "synthesis": response.content,
        "tokens_used": state.tokens_used + token_cost,
    }


async def gap_analyzer(state: ResearchState) -> dict[str, Any]:
    """Identify knowledge gaps in the current research.

    Compares findings against the original research question and sub-questions
    to determine what is missing. Returns gaps and a sufficiency flag.
    """
    logger.info(
        "Analyzing gaps (iteration %d/%d, tokens %d/%d)",
        state.iteration,
        state.max_iterations,
        state.tokens_used,
        state.token_budget,
    )

    prompt = (
        "You are a research quality analyst. Review the synthesis below and identify "
        "knowledge gaps -- important aspects of the research question that have not been "
        "adequately addressed, claims with low confidence, or areas where more evidence "
        "is needed.\n\n"
        "Return:\n"
        "- gaps: a list of specific knowledge gaps (empty list if research is sufficient)\n"
        "- is_sufficient: true if the research adequately covers the question, false otherwise\n\n"
        f"Research question: {state.research_question}\n\n"
        f"Sub-questions investigated:\n" + "\n".join(f"- {q}" for q in state.research_plan) + "\n\n"
        f"Current synthesis:\n{state.synthesis[:3000]}\n\n"
        f"Number of sources: {len(state.sources)}\n"
        f"Number of findings: {len(state.findings)}\n"
        f"Low confidence findings: {sum(1 for f in state.findings if f.confidence < 0.5)}"
    )

    structured_llm = llm.with_structured_output(GapAnalysis)
    analysis = await structured_llm.ainvoke(
        [
            SystemMessage(content="You are a strict research quality analyst."),
            HumanMessage(content=prompt),
        ]
    )

    logger.info(
        "Gap analysis: %d gaps found, sufficient=%s", len(analysis.gaps), analysis.is_sufficient
    )

    return {
        "gaps": []
        if analysis.is_sufficient and state.findings
        else (analysis.gaps or [state.research_question]),
        "tokens_used": state.tokens_used + 800,
    }


async def report_writer(state: ResearchState) -> dict[str, Any]:
    """Generate the final structured research report with citations.

    Produces a report with: Executive Summary, Key Findings, Detailed Analysis,
    Contradictions and Uncertainties, and a numbered References section.
    """
    logger.info(
        "Writing final report (%d findings, %d sources)", len(state.findings), len(state.sources)
    )

    if not state.findings:
        return {"final_report": "Insufficient evidence: no supported findings."}
    references = state.sources

    ref_list = ""
    for i, ref in enumerate(references, 1):
        ref_list += f"[{i}] {ref.title or 'Untitled'} - {ref.url}\n"

    url_to_ref: dict[str, int] = {ref.url: i + 1 for i, ref in enumerate(references)}

    findings_text = ""
    for finding in state.findings:
        ref_numbers = [str(url_to_ref[u]) for u in finding.citations if u in url_to_ref]
        ref_str = ", ".join(ref_numbers) if ref_numbers else "uncited"
        findings_text += (
            f"- {finding.claim} [refs: {ref_str}] (confidence: {finding.confidence:.1f})\n"
        )

    prompt = (
        "You are a professional research report writer. Generate a comprehensive, "
        "well-structured research report based on the following synthesis and findings.\n\n"
        "The report MUST include these sections:\n"
        "1. Executive Summary (2-3 paragraphs)\n"
        "2. Key Findings (bulleted list of the most important discoveries)\n"
        "3. Detailed Analysis (organized by theme, with inline citations using [N] notation)\n"
        "4. Contradictions and Uncertainties (areas of disagreement or low confidence)\n"
        "5. Recommendations for Further Research\n"
        "Do not write a References section; the application appends it.\n\n"
        "Use [N] notation for inline citations, where N corresponds to the reference number.\n\n"
        f"Research question: {state.research_question}\n\n"
        f"Synthesis:\n{state.synthesis}\n\n"
        f"Findings:\n{findings_text}\n\n"
        f"References:\n{ref_list}\n\n"
        f"Research statistics:\n"
        f"- Iterations completed: {state.iteration}\n"
        f"- Sources consulted: {len(state.sources)}\n"
        f"- Findings extracted: {len(state.findings)}\n"
        f"- Estimated tokens: {state.tokens_used}"
    )

    response = await creative_llm.ainvoke(
        [
            SystemMessage(
                content="You are an expert research report writer. Write clearly, cite rigorously, and flag uncertainties."
            ),
            HumanMessage(content=prompt),
        ]
    )

    token_cost = len(prompt) // 4 + len(response.content) // 4
    logger.info("Final report generated (%d characters)", len(response.content))

    return {
        "final_report": response.content + "\n\n## References\n" + ref_list,
        "tokens_used": state.tokens_used + token_cost,
    }

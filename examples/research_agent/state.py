"""state.py -- State schema for the deep research agent."""

from __future__ import annotations

from typing import Annotated, Optional

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class Source(BaseModel):
    """A single source discovered during research."""

    url: str = Field(description="URL of the source.")
    title: str = Field(default="", description="Title of the source page or paper.")
    content: str = Field(default="", description="Extracted text content.")
    relevance_score: float = Field(
        default=0.0, ge=0.0, le=1.0, description="Relevance to the research question."
    )


class Finding(BaseModel):
    """A single research finding backed by evidence."""

    claim: str = Field(description="The factual claim or insight.")
    evidence: str = Field(default="", description="Supporting evidence extracted from sources.")
    citations: list[str] = Field(default_factory=list, description="URLs of supporting sources.")
    confidence: float = Field(
        default=0.5, ge=0.0, le=1.0, description="Confidence in this finding."
    )


class ResearchState(BaseModel):
    """Typed state flowing through the research agent graph.

    Fields are organized by lifecycle: input, planning, search,
    analysis, quality, budget, and output.
    """

    # -- Conversation --
    messages: Annotated[list[BaseMessage], add_messages] = Field(default_factory=list)

    # -- Input --
    research_question: str = Field(default="", description="The original research question.")

    # -- Planning --
    research_plan: list[str] = Field(
        default_factory=list, description="Sub-questions to investigate."
    )

    # -- Search --
    sources: list[Source] = Field(default_factory=list, description="All discovered sources.")
    seen_urls: set[str] = Field(default_factory=set, description="URLs already processed (dedup).")
    batch_start: int = 0  # First source added in the most recent search

    # -- Analysis --
    findings: list[Finding] = Field(
        default_factory=list, description="Extracted research findings."
    )
    synthesis: str = Field(default="", description="Current synthesis draft.")

    # -- Quality --
    gaps: list[str] = Field(default_factory=list, description="Identified knowledge gaps.")

    # -- Iteration control --
    iteration: int = Field(default=0, description="Current deepening iteration.")
    max_iterations: int = Field(default=3, description="Maximum deepening iterations.")

    # -- Budget --
    token_budget: int = Field(default=100000, description="Estimated token target.")
    tokens_used: int = Field(default=0, description="Running total of tokens consumed.")

    # -- Output --
    final_report: Optional[str] = Field(default=None, description="The completed research report.")

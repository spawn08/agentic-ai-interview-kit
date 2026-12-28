from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

WORKFLOW_TASK_QUEUE = "research-workflows"
ACTIVITY_TASK_QUEUE = "research-activities"


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


class LLMRequest(BaseModel):
    """Request payload for an LLM call activity."""

    prompt: str
    system_prompt: str = ""
    model: str
    temperature: float = 0.0
    max_tokens: int = 4096


class LLMResponse(BaseModel):
    """Response from an LLM call activity."""

    content: str
    model: str
    cost_usd: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ToolRequest(BaseModel):
    """Request to execute a tool with arguments."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = 30


class ToolResponse(BaseModel):
    """Result from a tool execution."""

    tool_name: str
    result: Any = None
    error: Optional[str] = None
    duration_ms: int = 0


class Document(BaseModel):
    """A retrieved document from the knowledge base."""

    content: str
    source: str
    relevance_score: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequest(BaseModel):
    """Payload sent to a human reviewer for approval."""

    workflow_id: str
    summary: str
    artifacts: list[str] = Field(default_factory=list)
    requester: str = ""
    urgency: str = "normal"


class ApprovalResponse(BaseModel):
    """Human reviewer's decision."""

    approved: bool
    reviewer: str
    comments: str = ""


class ResearchRequest(BaseModel):
    """Input to the research analysis workflow."""

    question: str
    model: str
    budget_usd: float = 5.0
    max_iterations: int = 3
    requires_approval: bool = True
    approval_timeout_hours: int = 48
    sources: list[str] = Field(default_factory=lambda: ["web", "academic", "internal"])


class SynthesisResult(BaseModel):
    """Output from the synthesis LLM call."""

    content: str
    confidence: float = 0.0
    gaps: list[str] = Field(default_factory=list)
    cost_usd: float = 0.0


class ResearchPlan(BaseModel):
    """Structured research plan from the planning phase."""

    sub_questions: list[str] = Field(default_factory=list)
    strategy: str = ""
    cost_usd: float = 0.0


class WorkflowStatus(str, Enum):
    """Terminal states for the research workflow."""

    COMPLETE = "complete"
    REJECTED = "rejected"
    APPROVAL_TIMEOUT = "approval_timeout"
    BUDGET_EXHAUSTED = "budget_exhausted"
    FAILED = "failed"


class ResearchResult(BaseModel):
    """Final output of the research analysis workflow."""

    status: WorkflowStatus
    report: str = ""
    cost_usd: float = 0.0
    reviewer: str = ""
    iterations_used: int = 0
    sources_consulted: int = 0
    error: Optional[str] = None

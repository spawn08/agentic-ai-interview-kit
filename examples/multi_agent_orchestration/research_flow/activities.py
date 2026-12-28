from __future__ import annotations

import asyncio
import os
from typing import Any

from temporalio import activity

from .contracts import (
    ApprovalRequest,
    Document,
    LLMRequest,
    LLMResponse,
    ToolRequest,
    ToolResponse,
)

# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------


class BudgetExhaustedError(Exception):
    """Raised when the workflow's token budget is exhausted."""


class InvalidPromptError(Exception):
    """Raised when the prompt fails validation before sending to the LLM."""


class ToolNotFoundError(Exception):
    """Raised when the requested tool does not exist."""


class InvalidArgumentsError(Exception):
    """Raised when tool arguments fail validation."""


# ---------------------------------------------------------------------------
# Activity Definitions
# ---------------------------------------------------------------------------


@activity.defn
async def call_llm(request: LLMRequest) -> LLMResponse:
    """Temporal activity that wraps an LLM call via LangChain.

    Why wrap LLM calls as activities (not inline in the workflow):
    1. Activities run on activity workers, which can be scaled independently.
       You can run 50 activity workers to handle LLM call volume while running
       only 2 workflow workers for orchestration.
    2. Activities have built-in retry with configurable backoff. This handles
       LLM provider rate limits (429s) without custom retry logic.
    3. This call relies on start-to-close timeout, not periodic heartbeats.
    4. Activity results are persisted in Temporal's event history. If the
       workflow replays after a crash, it reads the stored LLM response
       instead of re-calling the API. This saves money and ensures
       deterministic replay.
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    if not request.prompt.strip():
        raise InvalidPromptError("Prompt cannot be empty.")

    messages = []
    if request.system_prompt:
        messages.append(SystemMessage(content=request.system_prompt))
    messages.append(HumanMessage(content=request.prompt))

    llm = ChatOpenAI(
        model=request.model,
        temperature=request.temperature,
        max_tokens=request.max_tokens,
    )

    # A retry can repeat this call before its result is recorded.
    response = await llm.ainvoke(messages)

    # Extract token usage for cost tracking
    usage = response.response_metadata.get("token_usage", {})
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)

    # Cost calculation: USD per 1M tokens from your pricing config (required; no defaults)
    p_in = float(os.environ["PRICING_INPUT_PER_MILLION"])
    p_out = float(os.environ["PRICING_OUTPUT_PER_MILLION"])
    cost_usd = (prompt_tokens * p_in + completion_tokens * p_out) / 1_000_000

    return LLMResponse(
        content=response.content,
        model=request.model,
        cost_usd=round(cost_usd, 6),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


@activity.defn
async def execute_tool(request: ToolRequest) -> ToolResponse:
    """Execute a tool with timeout and error handling.

    Tools are registered in a simple dispatch table. In production, this would
    integrate with your tool registry, apply sandboxing for code execution
    tools, and enforce per-tool rate limits.
    """
    import time

    start = time.monotonic()

    # Tool dispatch table
    tool_registry: dict[str, Any] = {
        "web_search": _tool_web_search,
        "calculator": _tool_calculator,
        "code_executor": _tool_code_executor,
    }

    tool_fn = tool_registry.get(request.tool_name)
    if tool_fn is None:
        raise ToolNotFoundError(f"Tool '{request.tool_name}' is not registered.")

    try:
        result = await asyncio.wait_for(
            tool_fn(**request.arguments),
            timeout=request.timeout_seconds,
        )
        duration_ms = int((time.monotonic() - start) * 1000)
        return ToolResponse(
            tool_name=request.tool_name,
            result=result,
            duration_ms=duration_ms,
        )
    except asyncio.TimeoutError:
        duration_ms = int((time.monotonic() - start) * 1000)
        return ToolResponse(
            tool_name=request.tool_name,
            error=f"Tool execution timed out after {request.timeout_seconds}s.",
            duration_ms=duration_ms,
        )
    except Exception as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        return ToolResponse(
            tool_name=request.tool_name,
            error=str(exc),
            duration_ms=duration_ms,
        )


@activity.defn
async def search_knowledge_base(query: str) -> list[Document]:
    """RAG retrieval as a durable activity.

    In production, this would call a vector database (Pinecone, Weaviate,
    pgvector) with the query embedding. Here we simulate retrieval with
    a mock implementation that returns structured documents.

    Why this is an activity and not inline:
    - Vector DB calls can fail transiently (network, overloaded index).
      Temporal retries handle this automatically.
    - Results are persisted. If the workflow replays, it skips the search
      and reads the stored documents.
    - Search can be slow (embedding + ANN lookup + reranking). Heartbeating
      lets Temporal distinguish "slow" from "stuck".
    """
    activity.heartbeat(f"Searching for: {query[:100]}")

    # Simulated retrieval -- replace with actual vector DB call
    documents = [
        Document(
            content=f"Relevant finding for '{query}': Based on analysis of "
            f"available sources, the key factors include market dynamics, "
            f"technological trends, and regulatory considerations.",
            source="internal_kb",
            relevance_score=0.87,
            metadata={"chunk_id": "doc_001", "section": "analysis"},
        ),
        Document(
            content=f"Secondary source for '{query}': Historical data suggests "
            f"a pattern of incremental improvement with periodic disruption "
            f"events that reset competitive dynamics.",
            source="academic_db",
            relevance_score=0.74,
            metadata={"chunk_id": "doc_002", "section": "history"},
        ),
    ]

    return documents


@activity.defn
async def request_human_approval(request: ApprovalRequest) -> None:
    """Send an approval request to a human reviewer.

    This activity does NOT wait for the approval. It sends a notification
    (email, Slack, PagerDuty) and returns immediately. The actual approval
    arrives later as a Temporal Signal to the workflow.

    Why separate the notification from the wait:
    - The notification is an activity (has side effects, can fail, should retry).
    - The wait is workflow logic (deterministic, can last days, survives replays).
    - Mixing them would make the activity block for hours/days, which is not
      how Temporal activities are designed.
    """
    activity.heartbeat("Sending approval request")

    # In production: send email, post to Slack, create Jira ticket, etc.
    activity.logger.info(
        f"Approval requested for workflow {request.workflow_id}: {request.summary}"
    )


# ---------------------------------------------------------------------------
# Tool Implementations (used by execute_tool activity)
# ---------------------------------------------------------------------------


async def _tool_web_search(query: str, num_results: int = 5) -> list[dict[str, str]]:
    """Simulated web search. Replace with Tavily, SerpAPI, or Brave Search."""
    return [
        {
            "title": f"Result {i} for: {query}",
            "url": f"https://example.com/result-{i}",
            "snippet": f"Relevant information about {query} from source {i}.",
        }
        for i in range(1, num_results + 1)
    ]


async def _tool_calculator(expression: str) -> float:
    """Demo calculator: one binary operation on two integer operands."""
    import operator
    import re

    match = re.fullmatch(r"(-?\d{1,12})\s*([+*/-])\s*(-?\d{1,12})", expression.strip())
    if not match:
        raise InvalidArgumentsError("Expected two integers and one operator")
    left, op, right = match.groups()
    operations = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
    return operations[op](float(left), float(right))


async def _tool_code_executor(code: str, language: str = "python") -> str:
    """Placeholder for sandboxed code execution."""
    return f"Code execution result for {language}: (sandboxed execution placeholder)"

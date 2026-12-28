from __future__ import annotations

from datetime import timedelta

from temporalio.common import RetryPolicy

# ---------------------------------------------------------------------------
# Retry Policies
# ---------------------------------------------------------------------------


LLM_RETRY_POLICY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=60),
    maximum_attempts=5,
    non_retryable_error_types=[
        "BudgetExhaustedError",
        "InvalidPromptError",
        "AuthenticationError",
    ],
)
"""LLM calls: retry with exponential backoff for rate limits and transient errors.
Budget exhaustion and invalid prompts are permanent failures -- retrying wastes money."""


TOOL_RETRY_POLICY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=3,
    non_retryable_error_types=[
        "ToolNotFoundError",
        "InvalidArgumentsError",
    ],
)
"""Tool executions: fewer retries, shorter intervals. Tool failures are often
deterministic (wrong arguments) rather than transient."""


SEARCH_RETRY_POLICY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=1.5,
    maximum_interval=timedelta(seconds=15),
    maximum_attempts=4,
)
"""Search/RAG retrieval: moderate retry for network or index transient errors."""

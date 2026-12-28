from __future__ import annotations

import asyncio

from temporalio.worker import Worker

from .activities import (
    call_llm,
    execute_tool,
    request_human_approval,
    search_knowledge_base,
)
from .connection import connect
from .contracts import ACTIVITY_TASK_QUEUE, WORKFLOW_TASK_QUEUE
from .workflow import ResearchAnalysisWorkflow

# ---------------------------------------------------------------------------
# Worker Configuration
# ---------------------------------------------------------------------------


async def run_workers() -> None:
    """Start workflow and activity workers.

    Why separate workers for workflows and activities:

    1. Workflow workers replay deterministically. They must not perform I/O
       or have side effects. They are CPU-light (just decision logic) and
       can handle thousands of concurrent workflows.

    2. Activity workers run the actual work: LLM API calls, database queries,
       HTTP requests. They are I/O-heavy and their concurrency should be tuned
       to match external API rate limits.

    3. Scaling them independently is critical. During a traffic spike, you
       might need 20 activity workers to handle LLM call volume but only
       2 workflow workers for orchestration. Coupling them wastes resources.

    4. Fault isolation: if an activity worker's LLM calls are slow due to
       provider issues, workflow workers are unaffected. Workflows continue
       making decisions; they just wait longer for activity results.
    """
    client = await connect()

    # Workflow worker: handles orchestration logic
    workflow_worker = Worker(
        client,
        task_queue=WORKFLOW_TASK_QUEUE,
        workflows=[ResearchAnalysisWorkflow],
    )

    # Activity worker: handles LLM calls, tool execution, search
    activity_worker = Worker(
        client,
        task_queue=ACTIVITY_TASK_QUEUE,
        activities=[
            call_llm,
            execute_tool,
            search_knowledge_base,
            request_human_approval,
        ],
        max_concurrent_activities=20,  # Control LLM API concurrency
    )

    # Run both workers concurrently
    print("Starting workflow and activity workers...")
    await asyncio.gather(
        workflow_worker.run(),
        activity_worker.run(),
    )

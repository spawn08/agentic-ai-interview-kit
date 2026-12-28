from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any

from .connection import connect
from .contracts import WORKFLOW_TASK_QUEUE, ResearchRequest, ResearchResult
from .workers import run_workers
from .workflow import ResearchAnalysisWorkflow

# ---------------------------------------------------------------------------
# Client: Starting and Interacting with Workflows
# ---------------------------------------------------------------------------


async def start_research(question: str, budget: float = 5.0) -> str:
    """Start a new research workflow and return its workflow ID."""
    client = await connect()

    workflow_id = f"research-{uuid.uuid4().hex[:12]}"

    await client.start_workflow(
        ResearchAnalysisWorkflow.run,
        ResearchRequest(
            question=question,
            model=os.environ["AGENT_MODEL"],
            budget_usd=budget,
            requires_approval=True,
            max_iterations=3,
        ),
        id=workflow_id,
        task_queue=WORKFLOW_TASK_QUEUE,
    )

    print(f"Started workflow: {workflow_id}")
    print(f"  Question: {question}")
    print(f"  Budget: ${budget:.2f}")
    return workflow_id


async def send_approval(workflow_id: str, approved: bool, reviewer: str) -> None:
    """Send an approval signal to a running workflow.

    This could be called from:
    - A web UI button click
    - A Slack bot slash command
    - A CLI tool
    - An automated approval policy engine
    """
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)

    await handle.signal(
        ResearchAnalysisWorkflow.approve,
        args=[approved, reviewer],
    )

    print(f"Sent approval signal to {workflow_id}: approved={approved}, reviewer={reviewer}")


async def query_progress(workflow_id: str) -> dict[str, Any]:
    """Query the current state of a running workflow.

    Queries are read-only and instant -- they do not affect the workflow's
    execution or consume activity worker resources.
    """
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)

    progress = await handle.query(ResearchAnalysisWorkflow.get_progress)

    print(f"Workflow {workflow_id} progress:")
    for key, value in progress.items():
        print(f"  {key}: {value}")

    return progress


async def get_result(workflow_id: str) -> ResearchResult:
    """Wait for a workflow to complete and return its result."""
    client = await connect()
    handle = client.get_workflow_handle(workflow_id)

    result = ResearchResult.model_validate(await handle.result())
    print(f"\nWorkflow {workflow_id} completed:")
    print(f"  Status: {result.status}")
    print(f"  Cost: ${result.cost_usd:.4f}")
    print(f"  Iterations: {result.iterations_used}")
    print(f"  Sources: {result.sources_consulted}")

    if result.report:
        print(f"\n  Report preview: {result.report[:200]}...")

    return result


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


async def main() -> None:
    """Demonstrate the full workflow lifecycle."""
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python multi_agent_orchestration.py workers      # Start workers")
        print("  python multi_agent_orchestration.py start <q>    # Start research")
        print("  python multi_agent_orchestration.py approve <id> # Approve workflow")
        print("  python multi_agent_orchestration.py reject <id>  # Reject workflow")
        print("  python multi_agent_orchestration.py status <id>  # Query progress")
        print("  python multi_agent_orchestration.py result <id>  # Get final result")
        return

    command = sys.argv[1]

    if command == "workers":
        await run_workers()

    elif command == "start":
        question = (
            sys.argv[2]
            if len(sys.argv) > 2
            else "What are the key trends in AI agent architectures for 2025?"
        )
        await start_research(question)

    elif command == "approve":
        workflow_id = sys.argv[2]
        reviewer = sys.argv[3] if len(sys.argv) > 3 else "reviewer@company.com"
        await send_approval(workflow_id, True, reviewer)

    elif command == "reject":
        workflow_id = sys.argv[2]
        reviewer = sys.argv[3] if len(sys.argv) > 3 else "reviewer@company.com"
        await send_approval(workflow_id, False, reviewer)

    elif command == "status":
        workflow_id = sys.argv[2]
        await query_progress(workflow_id)

    elif command == "result":
        workflow_id = sys.argv[2]
        await get_result(workflow_id)

    else:
        print(f"Unknown command: {command}")


if __name__ == "__main__":
    asyncio.run(main())

"""Prepare the real Temporal sandbox, then exercise the decision boundary locally."""

import asyncio
from unittest.mock import patch

from research_flow.workflow import ResearchAnalysisWorkflow
from temporalio import workflow
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner


async def check():
    definition = workflow._Definition.must_from_class(ResearchAnalysisWorkflow)
    SandboxedWorkflowRunner().prepare_workflow(definition)
    case = ResearchAnalysisWorkflow()
    await case.approve(True, "early")
    assert case._approved is None
    case._current_phase = "awaiting_approval"
    with patch.object(workflow, "logger"):
        await case.approve(False, "reviewer")
        await case.approve(True, "late")
    assert case._approved is False and case._reviewer == "reviewer"
    print("Sandbox prepared; first in-phase decision retained")


if __name__ == "__main__":
    asyncio.run(check())

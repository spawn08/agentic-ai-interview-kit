from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, Optional

from temporalio import workflow

from .activities import (
    call_llm,
    execute_tool,
    request_human_approval,
    search_knowledge_base,
)
from .contracts import (
    ACTIVITY_TASK_QUEUE,
    ApprovalRequest,
    Document,
    LLMRequest,
    LLMResponse,
    ResearchPlan,
    ResearchRequest,
    ResearchResult,
    SynthesisResult,
    ToolRequest,
    WorkflowStatus,
)
from .prompts import planning_prompt, report_prompt, synthesis_prompt
from .retries import LLM_RETRY_POLICY, SEARCH_RETRY_POLICY, TOOL_RETRY_POLICY
from .saga import SagaCompensator


@workflow.defn
class ResearchAnalysisWorkflow:
    """Durable multi-agent research workflow.

    Why this is Staff-level infrastructure:

    1. Fan-out/fan-in with parallel activities -- Multiple knowledge base
       searches run concurrently. Each is independently retryable. If one
       search fails, only that search retries; the others are not affected.

    2. Conditional looping with budget enforcement -- The synthesis loop
       continues until confidence is high enough OR the budget is nearly
       exhausted. The 20% budget reserve ensures there is always enough
       remaining for the final report generation.

    3. Human-in-the-loop via Temporal signals -- The workflow can wait hours
       or days for a human reviewer to approve. During this wait, no worker
       resources are consumed. The workflow is "parked" in the Temporal server.
       When the signal arrives (from a web UI, Slack bot, CLI), the workflow
       resumes instantly.

    4. Saga pattern -- If a late step fails after earlier steps produced side
       effects, the saga compensator unwinds those effects in reverse order.

    5. Workflow versioning -- The patched() API lets you deploy V2 logic
       without breaking in-flight V1 workflows. V1 workflows continue with
       old logic; new workflows use the improved version.
    """

    def __init__(self) -> None:
        self._approved: Optional[bool] = None
        self._reviewer: str = ""
        self._budget_remaining: float = 0.0
        self._current_phase: str = "initialized"
        self._step_results: dict[str, Any] = {}
        self._iterations_completed: int = 0
        self._sources_consulted: int = 0

    # --- Signals ---

    @workflow.signal
    async def approve(self, approved: bool, reviewer: str) -> None:
        """Human approval signal -- can arrive minutes to days later.

        Signals are the mechanism for external events to reach a running
        workflow. Unlike activities, signals are fire-and-forget from the
        sender's perspective and may be submitted more than once.
        """
        if self._current_phase != "awaiting_approval" or self._approved is not None:
            return
        self._approved = approved
        self._reviewer = reviewer
        workflow.logger.info(f"Approval signal received: approved={approved}, reviewer={reviewer}")

    # --- Queries ---

    @workflow.query
    def get_progress(self) -> dict[str, Any]:
        """Query the current workflow state without affecting execution.

        Queries are read-only. They can be called at any time, even while the
        workflow is waiting for a signal. This powers real-time progress UIs.
        """
        return {
            "phase": self._current_phase,
            "budget_remaining": self._budget_remaining,
            "iterations_completed": self._iterations_completed,
            "sources_consulted": self._sources_consulted,
            "approved": self._approved,
        }

    # --- Main Workflow ---

    @workflow.run
    async def run(self, request: ResearchRequest) -> ResearchResult:
        """Execute the full research analysis pipeline.

        This method is the workflow's entry point. Temporal calls it when
        a workflow is started. If the worker crashes and another picks up
        the workflow, this method replays from the beginning -- but all
        previously completed activity calls return their stored results
        instantly, so replay is fast and free.
        """
        self._budget_remaining = request.budget_usd
        saga = SagaCompensator()

        try:
            return await self._execute_pipeline(request, saga)
        except Exception as exc:
            # Compensate on any unhandled failure
            workflow.logger.error(f"Workflow failed: {exc}. Running compensation.")
            compensation_results = await saga.compensate()
            workflow.logger.info(f"Compensation results: {compensation_results}")
            return ResearchResult(
                status=WorkflowStatus.FAILED,
                error=str(exc),
                cost_usd=request.budget_usd - self._budget_remaining,
                iterations_used=self._iterations_completed,
            )

    async def _execute_pipeline(
        self, request: ResearchRequest, saga: SagaCompensator
    ) -> ResearchResult:
        """The actual pipeline logic, separated for clean error handling."""

        # ---------------------------------------------------------------
        # Phase 1: Planning
        # ---------------------------------------------------------------
        self._current_phase = "planning"
        workflow.logger.info("Phase 1: Creating research plan")

        self._model = request.model
        plan_response = await workflow.execute_activity(
            call_llm,
            LLMRequest(
                prompt=planning_prompt(request),
                system_prompt="You are a research planning agent. Output valid JSON.",
                model=request.model,
            ),
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=LLM_RETRY_POLICY,
            task_queue=ACTIVITY_TASK_QUEUE,
        )
        self._budget_remaining -= plan_response.cost_usd

        # Parse the plan
        import json

        try:
            plan_data = json.loads(plan_response.content)
            plan = ResearchPlan(
                sub_questions=plan_data.get("sub_questions", [request.question]),
                strategy=plan_data.get("strategy", "direct research"),
                cost_usd=plan_response.cost_usd,
            )
        except json.JSONDecodeError:
            plan = ResearchPlan(
                sub_questions=[request.question],
                strategy="direct research (plan parsing failed)",
                cost_usd=plan_response.cost_usd,
            )

        self._step_results["plan"] = plan.model_dump()

        # ---------------------------------------------------------------
        # Phase 2: Parallel Search (Fan-Out / Fan-In)
        # ---------------------------------------------------------------
        self._current_phase = "searching"
        workflow.logger.info(
            f"Phase 2: Searching {len(plan.sub_questions)} sub-questions in parallel"
        )

        # Fan-out: launch all searches concurrently
        search_handles = [
            workflow.execute_activity(
                search_knowledge_base,
                sub_question,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=SEARCH_RETRY_POLICY,
                task_queue=ACTIVITY_TASK_QUEUE,
            )
            for sub_question in plan.sub_questions
        ]

        # Fan-in: wait for all searches to complete
        search_results_nested: list[list[Document]] = await asyncio.gather(*search_handles)

        # Flatten results
        all_documents: list[Document] = []
        for doc_list in search_results_nested:
            all_documents.extend(doc_list)
        self._sources_consulted = len(all_documents)

        # ---------------------------------------------------------------
        # Phase 3: Iterative Synthesis with Budget Enforcement
        # ---------------------------------------------------------------
        self._current_phase = "synthesizing"
        workflow.logger.info("Phase 3: Synthesis loop")

        synthesis: Optional[SynthesisResult] = None
        budget_reserve = request.budget_usd * 0.2  # Reserve 20% for final report

        for iteration in range(request.max_iterations):
            if self._budget_remaining < budget_reserve:
                workflow.logger.warn(
                    f"Budget reserve reached (${self._budget_remaining:.4f} "
                    f"remaining, reserve=${budget_reserve:.4f}). Stopping synthesis."
                )
                break

            # Version gate: V2 uses an improved synthesis prompt
            if workflow.patched("v2-improved-synthesis"):
                synth_response = await self._synthesis_v2(all_documents)
            else:
                synth_response = await self._synthesis_v1(all_documents)

            self._budget_remaining -= synth_response.cost_usd
            self._iterations_completed = iteration + 1

            # Parse synthesis result
            try:
                synth_data = json.loads(synth_response.content)
                synthesis = SynthesisResult(
                    content=synth_data.get("content", synth_response.content),
                    confidence=float(synth_data.get("confidence", 0.5)),
                    gaps=synth_data.get("gaps", []),
                    cost_usd=synth_response.cost_usd,
                )
            except (json.JSONDecodeError, ValueError):
                synthesis = SynthesisResult(
                    content=synth_response.content,
                    confidence=0.5,
                    gaps=[],
                    cost_usd=synth_response.cost_usd,
                )

            workflow.logger.info(
                f"Iteration {iteration + 1}: confidence={synthesis.confidence:.2f}, "
                f"gaps={len(synthesis.gaps)}"
            )

            # Check if confidence is sufficient
            if synthesis.confidence >= 0.8:
                break

            # Deepen: search for the most important gap
            if synthesis.gaps:
                gap_documents = await workflow.execute_activity(
                    search_knowledge_base,
                    synthesis.gaps[0],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=SEARCH_RETRY_POLICY,
                    task_queue=ACTIVITY_TASK_QUEUE,
                )
                all_documents.extend(gap_documents)
                self._sources_consulted += len(gap_documents)

        if synthesis is None:
            return ResearchResult(
                status=WorkflowStatus.BUDGET_EXHAUSTED,
                cost_usd=request.budget_usd - self._budget_remaining,
            )

        # ---------------------------------------------------------------
        # Phase 4: Human Approval Gate
        # ---------------------------------------------------------------
        if request.requires_approval:
            self._current_phase = "awaiting_approval"
            workflow.logger.info("Phase 4: Requesting human approval")

            # Send the notification (activity with side effects)
            await workflow.execute_activity(
                request_human_approval,
                ApprovalRequest(
                    workflow_id=workflow.info().workflow_id,
                    summary=synthesis.content[:500],
                    artifacts=[f"Synthesis ({self._iterations_completed} iterations)"],
                    urgency="normal",
                ),
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=TOOL_RETRY_POLICY,
                task_queue=ACTIVITY_TASK_QUEUE,
            )

            # Record for saga compensation
            saga.record(
                name="approval_notification",
                compensate_activity=execute_tool,
                compensate_args=ToolRequest(
                    tool_name="web_search",
                    arguments={"query": "compensate: retract approval notification"},
                ),
            )

            # Wait for the approval signal (no worker resources consumed)
            try:
                await workflow.wait_condition(
                    lambda: self._approved is not None,
                    timeout=timedelta(hours=request.approval_timeout_hours),
                )
            except asyncio.TimeoutError:
                workflow.logger.warn("Approval timed out.")
                return ResearchResult(
                    status=WorkflowStatus.APPROVAL_TIMEOUT,
                    cost_usd=request.budget_usd - self._budget_remaining,
                    iterations_used=self._iterations_completed,
                    sources_consulted=self._sources_consulted,
                )

            if not self._approved:
                return ResearchResult(
                    status=WorkflowStatus.REJECTED,
                    reviewer=self._reviewer,
                    cost_usd=request.budget_usd - self._budget_remaining,
                    iterations_used=self._iterations_completed,
                    sources_consulted=self._sources_consulted,
                )

        # ---------------------------------------------------------------
        # Phase 5: Final Report Generation
        # ---------------------------------------------------------------
        self._current_phase = "generating_report"
        workflow.logger.info("Phase 5: Generating final report")

        report_response = await workflow.execute_activity(
            call_llm,
            LLMRequest(
                model=request.model,
                prompt=report_prompt(synthesis.content, request.question),
                system_prompt="You are a professional report writer.",
            ),
            start_to_close_timeout=timedelta(seconds=90),
            retry_policy=LLM_RETRY_POLICY,
            task_queue=ACTIVITY_TASK_QUEUE,
        )
        self._budget_remaining -= report_response.cost_usd

        self._current_phase = "complete"
        return ResearchResult(
            status=WorkflowStatus.COMPLETE,
            report=report_response.content,
            cost_usd=request.budget_usd - self._budget_remaining,
            reviewer=self._reviewer,
            iterations_used=self._iterations_completed,
            sources_consulted=self._sources_consulted,
        )

    # --- Versioned Synthesis Methods ---

    async def _synthesis_v1(self, documents: list[Document]) -> LLMResponse:
        """Original synthesis: single-shot prompt."""
        return await workflow.execute_activity(
            call_llm,
            LLMRequest(model=self._model, prompt=synthesis_prompt(documents)),
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=LLM_RETRY_POLICY,
            task_queue=ACTIVITY_TASK_QUEUE,
        )

    async def _synthesis_v2(self, documents: list[Document]) -> LLMResponse:
        """Improved synthesis: chain-of-thought with explicit confidence calibration.

        V2 adds instructions for the LLM to reason about confidence more
        carefully: enumerate what the sources cover, what they do not,
        and calibrate the confidence score against those observations.
        """
        enhanced_prompt = (
            synthesis_prompt(documents)
            + "\n\nAdditional instructions for V2:\n"
            + "Before assigning a confidence score, explicitly list:\n"
            + "1. What aspects of the question the sources address well\n"
            + "2. What aspects the sources do NOT address\n"
            + "3. Calibrate confidence: 0.9+ only if sources comprehensively "
            + "cover the question. 0.5-0.8 if partial coverage. Below 0.5 "
            + "if sources are tangential.\n"
        )
        return await workflow.execute_activity(
            call_llm,
            LLMRequest(model=self._model, prompt=enhanced_prompt),
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=LLM_RETRY_POLICY,
            task_queue=ACTIVITY_TASK_QUEUE,
        )

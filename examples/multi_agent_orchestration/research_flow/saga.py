from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

from .contracts import ACTIVITY_TASK_QUEUE

# ---------------------------------------------------------------------------
# Saga Pattern: Compensation on Failure
# ---------------------------------------------------------------------------


@dataclass
class CompensationStep:
    """A recorded step with its compensating action."""

    name: str
    compensate_activity: Any  # The activity function to call for compensation
    compensate_args: Any  # Arguments for the compensation activity
    completed_at: str = ""


class SagaCompensator:
    """Tracks completed steps and runs compensating actions on failure.

    Example scenario: the workflow created a draft document (step 3), sent
    a notification to the review team (step 4), then failed on human approval
    (step 5). Compensation: retract the notification (step 4 compensation),
    delete the draft document (step 3 compensation) -- in reverse order.

    Why reverse order: later steps may depend on earlier steps' outputs.
    Compensating in reverse ensures dependencies are unwound correctly.
    For example, deleting a notification that references a draft document
    should happen before the draft is deleted, so the notification does not
    point to a missing resource during the compensation window.
    """

    def __init__(self) -> None:
        self._steps: list[CompensationStep] = []

    def record(
        self,
        name: str,
        compensate_activity: Any,
        compensate_args: Any,
    ) -> None:
        """Record a completed step with its compensation action."""
        from datetime import datetime, timezone

        self._steps.append(
            CompensationStep(
                name=name,
                compensate_activity=compensate_activity,
                compensate_args=compensate_args,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
        )

    async def compensate(self) -> list[str]:
        """Run all compensation actions in reverse order.

        Returns a list of compensation results (success or error messages).
        Compensation must be best-effort: if one compensation fails, continue
        with the remaining ones. Never raise from compensation -- log and
        continue.
        """
        results: list[str] = []
        for step in reversed(self._steps):
            try:
                await workflow.execute_activity(
                    step.compensate_activity,
                    step.compensate_args,
                    task_queue=ACTIVITY_TASK_QUEUE,
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=RetryPolicy(maximum_attempts=2),
                )
                results.append(f"Compensated: {step.name}")
            except Exception as exc:
                results.append(f"Compensation failed for {step.name}: {exc}")
        return results

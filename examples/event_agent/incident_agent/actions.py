from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

import redis.asyncio as aioredis

from .analysis import RecommendedAction
from .config import logger


class ActionLevel(int, Enum):
    """Autonomy levels in ascending order of risk.

    Level 0 (OBSERVE):   Log and notify only. No automated action.
    Level 1 (SUGGEST):   Create incident ticket with recommended actions.
    Level 2 (SAFE_AUTO): Execute safe, reversible actions automatically
                         (scale up, increase timeout, enable circuit breaker).
    Level 3 (FULL_AUTO): Execute all actions including restarts and rollbacks.
                         Requires explicit opt-in per service.
    """

    OBSERVE = 0
    SUGGEST = 1
    SAFE_AUTO = 2
    FULL_AUTO = 3


@dataclass
class ServiceConfig:
    """Per-service configuration for the action engine."""

    service: str
    autonomy_level: ActionLevel = ActionLevel.SUGGEST
    deploy_in_progress: bool = False
    oncall_channel: str = "#oncall-general"
    last_deploy_age_hours: float = 0.0
    max_replicas: int = 20
    min_replicas: int = 2


@dataclass
class ActionResult:
    """Outcome of attempting to execute a remediation action."""

    action: RecommendedAction
    status: str  # "executed", "pending_approval", "blocked_by_safety",
    # "blocked_by_autonomy", "failed"
    details: str = ""
    executed_at: Optional[datetime] = None


class ActionEngine:
    """Executes remediation actions with graduated autonomy.

    Why graduated autonomy matters:
    "The agent restarted production at 3 AM" is either a heroic save or
    a career-ending incident, depending on whether the restart was warranted.
    Graduated autonomy lets teams control the blast radius:

    - A new service starts at Level 0 (observe only) until the team trusts
      the agent's judgment for that service.
    - After a month with good recommendations, promote to Level 1 (auto-ticket).
    - After the agent correctly identifies and tickets 10 incidents, promote
      to Level 2 (safe auto-remediation).
    - Level 3 (full auto) is reserved for well-understood, battle-tested
      services where the risk of inaction (prolonged outage) exceeds
      the risk of automated action.

    This progression mirrors how we onboard human SREs: observe, shadow, handle
    safe tasks, eventually handle everything.
    """

    ACTION_CLASSIFICATION: dict[str, ActionLevel] = {
        "notify_oncall": ActionLevel.OBSERVE,
        "create_incident": ActionLevel.SUGGEST,
        "scale_up": ActionLevel.SAFE_AUTO,
        "enable_circuit_breaker": ActionLevel.SAFE_AUTO,
        "increase_timeout": ActionLevel.SAFE_AUTO,
        "restart_service": ActionLevel.FULL_AUTO,
        "rollback_deploy": ActionLevel.FULL_AUTO,
        "drain_traffic": ActionLevel.FULL_AUTO,
    }

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def execute(
        self, actions: list[RecommendedAction], service_config: ServiceConfig
    ) -> list[ActionResult]:
        """Process recommended actions through the autonomy and safety gates."""
        results = []

        for action in actions:
            required_level = self.ACTION_CLASSIFICATION.get(
                action.action_type, ActionLevel.FULL_AUTO
            )

            # Gate 1: Autonomy level check
            if required_level.value > service_config.autonomy_level.value:
                result = ActionResult(
                    action=action,
                    status="blocked_by_autonomy",
                    details=(
                        f"Action requires level {required_level.name} but "
                        f"service {service_config.service} is at level "
                        f"{service_config.autonomy_level.name}"
                    ),
                )
                logger.info(
                    "action_blocked_autonomy",
                    action=action.action_type,
                    service=service_config.service,
                    required=required_level.name,
                    configured=service_config.autonomy_level.name,
                )
                # Request human approval for blocked actions
                await self._request_approval(action, service_config)
                results.append(result)
                continue

            # Gate 2: Safety checks (non-negotiable regardless of level)
            safety_ok, safety_reason = await self._safety_check(action, service_config)
            if not safety_ok:
                result = ActionResult(
                    action=action,
                    status="blocked_by_safety",
                    details=safety_reason,
                )
                logger.warning(
                    "action_blocked_safety",
                    action=action.action_type,
                    service=service_config.service,
                    reason=safety_reason,
                )
                results.append(result)
                continue

            # Gate 3: Kill switch
            if await self._is_kill_switch_active():
                result = ActionResult(
                    action=action,
                    status="blocked_by_safety",
                    details="Global kill switch is active",
                )
                results.append(result)
                continue

            # All gates passed: execute
            result = await self._execute_action(action, service_config)
            results.append(result)

        return results

    async def _safety_check(
        self, action: RecommendedAction, config: ServiceConfig
    ) -> tuple[bool, str]:
        """Last-resort safety checks before execution.

        These are NON-NEGOTIABLE regardless of autonomy level. Even at Level 3,
        these checks block execution. They represent invariants that should
        never be violated by automated systems.
        """
        # Never take action during an active deploy
        if config.deploy_in_progress:
            return False, "Deploy in progress -- all automated actions suspended"

        # Never restart more than once per hour
        if action.action_type == "restart_service":
            recent = await self._recent_action_count(config.service, "restart_service", hours=1)
            if recent >= 1:
                return False, "Service already restarted within the last hour"

        # Never rollback a deploy older than 24 hours
        if action.action_type == "rollback_deploy":
            if config.last_deploy_age_hours > 24:
                return False, (
                    f"Last deploy is {config.last_deploy_age_hours:.1f}h old "
                    f"(max 24h for automated rollback)"
                )

        # Never scale beyond configured maximum
        if action.action_type == "scale_up":
            target = action.parameters.get("target_replicas", 0)
            if target > config.max_replicas:
                return False, (f"Target replicas {target} exceeds max {config.max_replicas}")

        return True, "OK"

    async def _execute_action(
        self, action: RecommendedAction, config: ServiceConfig
    ) -> ActionResult:
        """Execute a remediation action.

        In production, each action type dispatches to a specific executor:
        - scale_up -> Kubernetes API (kubectl scale / HPA adjustment)
        - restart_service -> Kubernetes API (kubectl rollout restart)
        - rollback_deploy -> ArgoCD / Flux rollback API
        - enable_circuit_breaker -> Service mesh config (Istio / Envoy)
        - drain_traffic -> Load balancer API / DNS weighted routing
        - notify_oncall -> PagerDuty / OpsGenie API
        - create_incident -> Incident management system API

        This implementation logs the action. Replace with actual API calls
        in production.
        """
        logger.info(
            "action_executing",
            action=action.action_type,
            target=action.target,
            params=action.parameters,
        )

        # Record action execution for rate limiting
        await self._record_action(config.service, action.action_type)

        return ActionResult(
            action=action,
            status="executed",
            details=f"Executed {action.action_type} on {action.target}",
            executed_at=datetime.now(timezone.utc),
        )

    async def _request_approval(self, action: RecommendedAction, config: ServiceConfig) -> None:
        """Send an approval request to the on-call channel.

        In production, this posts to Slack/Teams with approve/deny buttons
        that callback to an HTTP endpoint, which then executes the action.
        """
        logger.info(
            "approval_requested",
            action=action.action_type,
            service=config.service,
            channel=config.oncall_channel,
            reasoning=action.reasoning,
        )

    async def _recent_action_count(self, service: str, action_type: str, hours: int = 1) -> int:
        """Count how many times an action was executed recently."""
        key = f"actions:{service}:{action_type}"
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp()
        count = await self._redis.zcount(key, cutoff, "+inf")
        return count

    async def _record_action(self, service: str, action_type: str) -> None:
        """Record an action execution for rate limiting."""
        key = f"actions:{service}:{action_type}"
        now = datetime.now(timezone.utc).timestamp()
        await self._redis.zadd(key, {str(now): now})
        # Keep 24 hours of action history
        cutoff = now - 86400
        await self._redis.zremrangebyscore(key, "-inf", cutoff)
        await self._redis.expire(key, 86400)

    async def _is_kill_switch_active(self) -> bool:
        """Check the global kill switch."""
        return bool(await self._redis.exists("kill_switch:active"))

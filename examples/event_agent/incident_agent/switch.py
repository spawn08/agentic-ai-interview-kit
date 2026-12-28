from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

import redis.asyncio as aioredis

from .config import logger


class KillSwitch:
    """Emergency stop for all automated remediation.

    Activation methods:
    1. Manual: any team member sets the Redis key via CLI or Slack bot
    2. Auto (action failures): activates when action failure rate > 50%
       over the last 10 actions
    3. Auto (cost overrun): activates when LLM cost exceeds hourly budget
    4. External: PagerDuty / OpsGenie webhook sets the key

    Design principle: the kill switch is intentionally the SIMPLEST
    component in the system. It is a single Redis key check. There are
    no conditions, no exceptions, no overrides. When active, the agent
    still observes, logs, and analyzes -- it just cannot take action.
    This means you never lose observability, even during a kill switch
    activation.

    The kill switch key includes metadata (who activated it, why, when)
    for post-incident review.
    """

    KEY = "kill_switch:active"

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def activate(self, reason: str, activated_by: str) -> None:
        """Activate the kill switch with metadata."""
        metadata = json.dumps(
            {
                "reason": reason,
                "activated_by": activated_by,
                "activated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        await self._redis.set(self.KEY, metadata)
        logger.critical("kill_switch_activated", reason=reason, activated_by=activated_by)

    async def deactivate(self, deactivated_by: str) -> None:
        """Deactivate the kill switch. Requires explicit human action."""
        await self._redis.delete(self.KEY)
        logger.warning("kill_switch_deactivated", deactivated_by=deactivated_by)

    async def is_active(self) -> bool:
        """Check if the kill switch is currently active."""
        return bool(await self._redis.exists(self.KEY))

    async def get_metadata(self) -> Optional[dict]:
        """Return activation metadata if active, else None."""
        raw = await self._redis.get(self.KEY)
        if raw:
            return json.loads(raw)
        return None

    async def auto_check_action_failures(
        self, service: str, redis_client: aioredis.Redis, threshold: float = 0.5
    ) -> None:
        """Automatically activate if recent action failure rate exceeds threshold."""
        key = f"action_results:{service}"
        recent = await redis_client.lrange(key, 0, 9)  # last 10 results
        if len(recent) < 5:
            return  # not enough data

        failures = sum(1 for r in recent if json.loads(r).get("status") == "failed")
        failure_rate = failures / len(recent)

        if failure_rate > threshold:
            await self.activate(
                reason=f"Auto: action failure rate {failure_rate:.0%} "
                f"exceeds {threshold:.0%} threshold for {service}",
                activated_by="auto_safety",
            )

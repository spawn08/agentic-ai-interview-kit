from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import redis.asyncio as aioredis

from .actions import ActionResult
from .analysis import Analysis
from .config import logger
from .events import Event
from .rules import RuleMatch
from .windows import ServiceState


@dataclass
class DecisionRecord:
    """Complete record of an agent decision for audit purposes."""

    decision_id: str
    timestamp: datetime
    service: str
    trigger_event_id: str
    service_state_snapshot: str
    rule_matches: list[str]
    llm_analysis_summary: str
    llm_confidence: float
    recommended_actions: list[str]
    action_results: list[str]
    total_latency_ms: float


class AuditLog:
    """Immutable audit trail for all agent decisions.

    Every decision -- whether it resulted in action, was blocked by safety,
    or was a no-op -- is recorded with the full decision context. This
    serves three purposes:

    1. Post-incident review: "Why did the agent restart api-gateway at 3:42 AM?"
    2. Tuning: identify false positives and adjust rules/thresholds
    3. Compliance: prove that automated actions followed defined policies

    In production, this writes to an append-only store (Kafka topic,
    S3 + Athena, or a time-series database). Redis is used here for
    simplicity.
    """

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def record_decision(
        self,
        event: Event,
        state: ServiceState,
        matches: list[RuleMatch],
        analysis: Optional[Analysis],
        action_results: list[ActionResult],
        latency_ms: float,
    ) -> str:
        """Record a complete decision chain."""
        decision_id = hashlib.sha256(f"{event.event_id}:{time.time()}".encode()).hexdigest()[:16]

        record = DecisionRecord(
            decision_id=decision_id,
            timestamp=datetime.now(timezone.utc),
            service=event.source,
            trigger_event_id=event.event_id,
            service_state_snapshot=state.to_prompt_text(),
            rule_matches=[f"{m.rule_name}: {m.description}" for m in matches],
            llm_analysis_summary=analysis.summary if analysis else "N/A",
            llm_confidence=analysis.confidence if analysis else 0.0,
            recommended_actions=[
                f"{a.action_type} on {a.target}"
                for a in (analysis.recommended_actions if analysis else [])
            ],
            action_results=[
                f"{r.action.action_type}: {r.status} - {r.details}" for r in action_results
            ],
            total_latency_ms=latency_ms,
        )

        # Store in Redis sorted set for time-range queries
        key = f"audit:{event.source}"
        await self._redis.zadd(
            key,
            {json.dumps(record.__dict__, default=str): record.timestamp.timestamp()},
        )
        # Retain 30 days of audit history
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).timestamp()
        await self._redis.zremrangebyscore(key, "-inf", cutoff)

        logger.info(
            "decision_recorded",
            decision_id=decision_id,
            service=event.source,
            rule_matches=len(matches),
            actions_executed=sum(1 for r in action_results if r.status == "executed"),
            latency_ms=f"{latency_ms:.1f}",
        )
        return decision_id

    async def get_recent_decisions(self, service: str, hours: int = 24) -> list[dict]:
        """Retrieve recent decisions for a service."""
        key = f"audit:{service}"
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp()
        raw = await self._redis.zrangebyscore(key, cutoff, "+inf")
        return [json.loads(r) for r in raw]

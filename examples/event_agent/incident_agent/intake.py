from __future__ import annotations

import time
from typing import Optional

import redis.asyncio as aioredis
from openai import AsyncOpenAI

from .actions import ActionEngine, ActionResult, ServiceConfig
from .analysis import LLMReasoner
from .audit import AuditLog
from .config import (
    KAFKA_BOOTSTRAP,
    KAFKA_GROUP_ID,
    KAFKA_TOPICS,
    LLM_CONFIDENCE_THRESHOLD,
    REDIS_URL,
    logger,
)
from .events import Event
from .history import HistoricalContextStore
from .kafka import EventConsumer
from .receipts import IdempotencyGuard
from .rules import RuleEngine
from .switch import KillSwitch
from .windows import WindowedStateAggregator


class EventProcessor:
    """Main processing loop: consume -> aggregate -> rules -> (LLM) -> act.

    Processing pipeline per event:
    1. Deserialize and validate           (fast, every event)
    2. Idempotency check                  (fast, every event)
    3. Update service state window        (fast, every event)
    4. Run rule engine against state      (fast, every event)
    5. If rules trigger: invoke LLM       (slow, ~5% of events)
    6. If LLM recommends: action engine   (rare, ~1% of events)

    This 95/5 split is the key cost optimization. Without the rule engine
    pre-filter, LLM costs would be 20x higher.
    """

    def __init__(self) -> None:
        self._redis: Optional[aioredis.Redis] = None
        self._consumer: Optional[EventConsumer] = None
        self._dedup: Optional[IdempotencyGuard] = None
        self._aggregator: Optional[WindowedStateAggregator] = None
        self._rules: Optional[RuleEngine] = None
        self._reasoner: Optional[LLMReasoner] = None
        self._action_engine: Optional[ActionEngine] = None
        self._kill_switch: Optional[KillSwitch] = None
        self._audit: Optional[AuditLog] = None
        self._history: Optional[HistoricalContextStore] = None
        self._config_store: dict[str, ServiceConfig] = {}
        self._running = False

    async def initialize(self, service_configs: list[ServiceConfig]) -> None:
        """Initialize all components."""
        self._redis = aioredis.from_url(REDIS_URL, decode_responses=True)
        self._consumer = EventConsumer(KAFKA_TOPICS, KAFKA_BOOTSTRAP, KAFKA_GROUP_ID)
        self._dedup = IdempotencyGuard(self._redis)
        self._aggregator = WindowedStateAggregator(self._redis)
        self._rules = RuleEngine()
        self._reasoner = LLMReasoner(AsyncOpenAI())
        self._action_engine = ActionEngine(self._redis)
        self._kill_switch = KillSwitch(self._redis)
        self._audit = AuditLog(self._redis)
        self._history = HistoricalContextStore(self._redis)

        for config in service_configs:
            self._config_store[config.service] = config

        await self._consumer.start()
        logger.info("processor_initialized", services=list(self._config_store.keys()))

    async def run(self) -> None:
        """Main event processing loop. Runs until stopped."""
        self._running = True
        logger.info("processor_running")

        async for event, kafka_msg in self._consumer.consume():
            if not self._running:
                break

            start_time = time.monotonic()

            try:
                await self._process_single_event(event, start_time)
            except Exception as exc:
                logger.error("event_processing_failed", event_id=event.event_id, error=str(exc))
                raise  # Stop before a later offset can skip the failed event.
            await self._consumer.commit(kafka_msg)

    async def _process_single_event(self, event: Event, start_time: float) -> None:
        """Process a single event through the full pipeline."""
        # Step 1: Idempotency check
        if await self._dedup.is_duplicate(event.event_id):
            logger.debug("event_duplicate", event_id=event.event_id)
            return

        # Step 2: Update service state
        await self._aggregator.add_event(event)

        # Step 3: Run rule engine
        state = await self._aggregator.get_service_state(event.source)
        matches = self._rules.evaluate(state)

        if not matches:
            # No anomaly detected. Mark processed and move on.
            await self._dedup.mark_processed(event.event_id)
            return

        logger.info("rules_triggered", service=event.source, matches=[m.rule_name for m in matches])

        # Step 4: LLM analysis (only for rule matches)
        historical = await self._history.get_similar_incidents(event.source, matches)
        analysis = await self._reasoner.analyze(state, matches, historical)

        action_results: list[ActionResult] = []

        # Step 5: Execute recommended actions
        if (
            analysis
            and analysis.recommended_actions
            and analysis.confidence >= LLM_CONFIDENCE_THRESHOLD
        ):
            service_config = self._config_store.get(
                event.source,
                ServiceConfig(service=event.source),  # default: Level 1
            )
            action_results = await self._action_engine.execute(
                analysis.recommended_actions, service_config
            )

        # Step 6: Audit trail (always, regardless of outcome)
        latency_ms = (time.monotonic() - start_time) * 1000
        await self._audit.record_decision(
            event=event,
            state=state,
            matches=matches,
            analysis=analysis,
            action_results=action_results,
            latency_ms=latency_ms,
        )

        await self._dedup.mark_processed(event.event_id)

    async def stop(self) -> None:
        """Graceful shutdown."""
        self._running = False
        if self._consumer:
            await self._consumer.stop()
        if self._redis:
            await self._redis.aclose()
        logger.info("processor_stopped")

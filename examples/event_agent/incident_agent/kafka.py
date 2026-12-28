from __future__ import annotations

from typing import Optional

from aiokafka import AIOKafkaConsumer, TopicPartition

from .config import logger
from .events import Event


class EventConsumer:
    """Kafka consumer with manual offset commits for at-least-once delivery.

    Why manual commits (not auto-commit):
    Auto-commit commits offsets on a timer regardless of whether processing
    succeeded. If the consumer crashes between an auto-commit and actual
    processing, events are silently lost. Manual commit after successful
    processing guarantees at-least-once delivery. The IdempotencyGuard
    reduces duplicate work while its Redis marker exists.

    Why a consumer group:
    Multiple agent instances share the same group ID. Kafka assigns each
    partition to exactly one instance, so events are processed once even
    when scaling horizontally. Rebalancing on instance failure is automatic.
    """

    def __init__(self, topics: list[str], bootstrap_servers: str, group_id: str) -> None:
        self._topics = topics
        self._bootstrap = bootstrap_servers
        self._group_id = group_id
        self._consumer: Optional[AIOKafkaConsumer] = None

    async def start(self) -> None:
        self._consumer = AIOKafkaConsumer(
            *self._topics,
            bootstrap_servers=self._bootstrap,
            group_id=self._group_id,
            enable_auto_commit=False,
            auto_offset_reset="latest",
        )
        await self._consumer.start()
        logger.info("consumer_started", topics=self._topics, group=self._group_id)

    async def stop(self) -> None:
        if self._consumer:
            await self._consumer.stop()
            logger.info("consumer_stopped")

    async def consume(self):
        """Yield deserialized Event objects. Caller must commit offsets."""
        async for msg in self._consumer:
            try:
                event = Event.model_validate_json(msg.value)
            except ValueError as exc:
                logger.error(
                    "event_parse_failed", error=str(exc), topic=msg.topic, offset=msg.offset
                )
                # Commit the bad message so we don't get stuck in a loop
                await self.commit(msg)
                continue
            yield event, msg

    async def commit(self, msg) -> None:
        """Advance only the processed partition."""
        partition = TopicPartition(msg.topic, msg.partition)
        await self._consumer.commit({partition: msg.offset + 1})

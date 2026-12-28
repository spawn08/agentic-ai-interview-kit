from __future__ import annotations

import redis.asyncio as aioredis


class IdempotencyGuard:
    """Deduplicates events using Redis SET with TTL.

    The combination of at-least-once Kafka delivery + this idempotency
    layer filters recently completed events. Each event_id is
    stored in Redis with a 24-hour TTL. If the same event_id arrives
    again (due to Kafka redelivery after a crash), it is skipped.

    Why 24-hour TTL: events older than 24 hours will never be redelivered
    by Kafka given our consumer lag monitoring. The TTL prevents unbounded
    Redis memory growth.
    """

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 86400):
        self._redis = redis_client
        self._ttl = ttl_seconds

    async def is_duplicate(self, event_id: str) -> bool:
        """Return True if this event has already been processed."""
        key = f"dedup:{event_id}"
        exists = await self._redis.exists(key)
        return bool(exists)

    async def mark_processed(self, event_id: str) -> None:
        """Record that this event has been successfully processed."""
        key = f"dedup:{event_id}"
        await self._redis.set(key, "1", ex=self._ttl)

from __future__ import annotations

import time
import uuid
from typing import Any, Optional

import redis.asyncio as redis
from pydantic import BaseModel

from .routes import PROVIDER_CONFIGS


class RateLimitResult(BaseModel):
    """Result of a rate limit check."""

    allowed: bool
    current_count: int
    limit: int
    retry_after_seconds: float = 0.0
    limiter_type: str = ""  # "rpm" or "tpm"


class RedisTokenBucketLimiter:
    """Sliding window rate limiter using Redis sorted sets.

    Why sorted sets, not simple counters: counters reset at window boundaries,
    creating burst-at-boundary problems. A sorted set of (timestamp, request_id)
    entries gives a true sliding window.

    Why Redis Lua scripts: multiple workers share rate limits. Without atomic
    operations, two workers can both check "under limit" and both proceed,
    exceeding the limit. The Lua script makes check-and-increment atomic.

    The limiter tracks two independent windows per provider:
    - RPM (requests per minute): each request adds one entry
    - TPM (tokens per minute): each request adds entries proportional to
      estimated token count
    """

    SLIDING_WINDOW_SCRIPT = """
    -- Remove entries older than the window start
    redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
    -- Count current entries in the window
    local count = redis.call('ZCARD', KEYS[1])
    if count < tonumber(ARGV[2]) then
        -- Under limit: add this request with its timestamp as score
        redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
        redis.call('EXPIRE', KEYS[1], tonumber(ARGV[5]))
        return 1  -- allowed
    end
    return 0  -- rejected
    """

    WINDOW_INFO_SCRIPT = """
    -- Remove expired entries first
    redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
    -- Return the count and the oldest entry's score
    local count = redis.call('ZCARD', KEYS[1])
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    if #oldest > 0 then
        return {count, oldest[2]}
    end
    return {count, 0}
    """

    def __init__(self, redis_client: redis.Redis, window_seconds: int = 60) -> None:
        self._redis = redis_client
        self._window_seconds = window_seconds
        self._check_script: Optional[Any] = None
        self._info_script: Optional[Any] = None

    async def _ensure_scripts(self) -> None:
        """Register Lua scripts with Redis (lazy initialization)."""
        if self._check_script is None:
            self._check_script = self._redis.register_script(self.SLIDING_WINDOW_SCRIPT)
        if self._info_script is None:
            self._info_script = self._redis.register_script(self.WINDOW_INFO_SCRIPT)

    async def check_rpm(self, provider_name: str, request_id: str | None = None) -> RateLimitResult:
        """Check and consume one RPM token for the given provider.

        Returns a RateLimitResult indicating whether the request is allowed.
        If rejected, retry_after_seconds indicates how long to wait.
        """
        await self._ensure_scripts()
        config = PROVIDER_CONFIGS.get(provider_name)
        if not config:
            return RateLimitResult(allowed=True, current_count=0, limit=0, limiter_type="rpm")

        key = f"ratelimit:rpm:{provider_name}"
        now = time.time()
        window_start = now - self._window_seconds
        rid = request_id or uuid.uuid4().hex
        ttl = self._window_seconds + 5  # small buffer beyond window

        result = await self._check_script(
            keys=[key],
            args=[
                str(window_start),  # ARGV[1]: remove entries before this
                str(config.rpm_limit),  # ARGV[2]: max allowed in window
                str(now),  # ARGV[3]: score for new entry
                rid,  # ARGV[4]: member value
                str(ttl),  # ARGV[5]: key TTL
            ],
        )

        allowed = result == 1
        retry_after = 0.0

        if not allowed:
            retry_after = await self._estimate_retry_after(key, now)

        # Get current count for observability
        info = await self._info_script(keys=[key], args=[str(window_start)])
        current_count = int(info[0]) if info else 0

        return RateLimitResult(
            allowed=allowed,
            current_count=current_count,
            limit=config.rpm_limit,
            retry_after_seconds=retry_after,
            limiter_type="rpm",
        )

    async def check_tpm(
        self,
        provider_name: str,
        estimated_tokens: int,
        request_id: str | None = None,
    ) -> RateLimitResult:
        """Check and consume TPM tokens for the given provider.

        Unlike RPM which adds one entry per request, TPM adds multiple entries
        proportional to the estimated token count. Each entry represents one
        token consumed.
        """
        await self._ensure_scripts()
        config = PROVIDER_CONFIGS.get(provider_name)
        if not config:
            return RateLimitResult(allowed=True, current_count=0, limit=0, limiter_type="tpm")

        key = f"ratelimit:tpm:{provider_name}"
        now = time.time()
        window_start = now - self._window_seconds
        ttl = self._window_seconds + 5

        # For TPM, we check if adding estimated_tokens would exceed the limit.
        # We use a single atomic check: if current_count + estimated_tokens <= limit.
        tpm_check_script = """
        redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
        local count = redis.call('ZCARD', KEYS[1])
        local tokens_needed = tonumber(ARGV[2])
        local limit = tonumber(ARGV[3])
        if (count + tokens_needed) <= limit then
            -- Add tokens_needed entries, each with a unique member
            for i = 1, tokens_needed do
                redis.call('ZADD', KEYS[1], ARGV[4], ARGV[5] .. ':' .. i)
            end
            redis.call('EXPIRE', KEYS[1], tonumber(ARGV[6]))
            return 1
        end
        return 0
        """

        # For large token counts, batch the entries to avoid huge Lua loops
        # Cap individual request tokens at a reasonable batch size
        batch_tokens = min(estimated_tokens, 1000)

        script = self._redis.register_script(tpm_check_script)
        rid = request_id or uuid.uuid4().hex

        result = await script(
            keys=[key],
            args=[
                str(window_start),
                str(batch_tokens),
                str(config.tpm_limit),
                str(now),
                rid,
                str(ttl),
            ],
        )

        allowed = result == 1
        retry_after = 0.0
        if not allowed:
            retry_after = await self._estimate_retry_after(key, now)

        # Current count
        await self._redis.zremrangebyscore(key, "-inf", str(window_start))
        current_count = await self._redis.zcard(key)

        return RateLimitResult(
            allowed=allowed,
            current_count=current_count,
            limit=config.tpm_limit,
            retry_after_seconds=retry_after,
            limiter_type="tpm",
        )

    async def check(
        self,
        provider_name: str,
        estimated_tokens: int,
        request_id: str | None = None,
    ) -> RateLimitResult:
        """Check both RPM and TPM limits. Returns the more restrictive result."""
        rid = request_id or uuid.uuid4().hex

        rpm_result = await self.check_rpm(provider_name, rid)
        if not rpm_result.allowed:
            return rpm_result

        tpm_result = await self.check_tpm(provider_name, estimated_tokens, rid)
        if not tpm_result.allowed:
            return tpm_result

        # Both passed -- return the RPM result (allowed=True)
        return rpm_result

    async def _estimate_retry_after(self, key: str, now: float) -> float:
        """Estimate how long until the oldest entry expires from the window."""
        oldest = await self._redis.zrange(key, 0, 0, withscores=True)
        if oldest:
            _, oldest_score = oldest[0]
            expires_at = float(oldest_score) + self._window_seconds
            wait = max(0.0, expires_at - now)
            return round(wait, 2)
        return 1.0  # Default wait if we cannot determine

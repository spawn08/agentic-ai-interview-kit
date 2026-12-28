from __future__ import annotations

import time
from typing import Any

import redis.asyncio as redis

from .routes import PROVIDER_CONFIGS


class BudgetExceededError(Exception):
    """Raised when a cost budget has been exceeded."""

    def __init__(self, scope: str, current: float, limit: float) -> None:
        self.scope = scope
        self.current = current
        self.limit = limit
        super().__init__(f"Budget exceeded for {scope}: ${current:.4f} >= ${limit:.4f}")


class CostTracker:
    """Track and enforce LLM usage costs at multiple granularities.

    Granularities:
    - Per-request: recorded for every call (audit trail)
    - Per-session: accumulated across a multi-turn conversation
    - Per-user: accumulated across all sessions for a user
    - Global hourly: total spend per hour (alerting and budgets)

    All state is in Redis for cross-worker consistency. Hourly rollups can be
    pushed to PostgreSQL by a background worker for long-term analytics.
    """

    PREFIX = "cost"

    def __init__(
        self,
        redis_client: redis.Redis,
        session_budget: float = 5.0,
        user_daily_budget: float = 50.0,
        global_hourly_budget: float = 500.0,
    ) -> None:
        self._redis = redis_client
        self._session_budget = session_budget
        self._user_daily_budget = user_daily_budget
        self._global_hourly_budget = global_hourly_budget

    async def record(
        self,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        session_id: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, float]:
        """Record a cost event and check budgets.

        Returns a dict of current spend at each scope.
        Raises BudgetExceededError if any budget is breached.
        """
        now = time.time()
        hour_key = time.strftime("%Y%m%d%H", time.gmtime(now))
        day_key = time.strftime("%Y%m%d", time.gmtime(now))

        pipe = self._redis.pipeline()

        # Global hourly spend
        global_key = f"{self.PREFIX}:global:hourly:{hour_key}"
        pipe.incrbyfloat(global_key, cost_usd)
        pipe.expire(global_key, 7200)  # Keep for 2 hours

        # Per-provider hourly spend
        provider_key = f"{self.PREFIX}:provider:{provider}:hourly:{hour_key}"
        pipe.incrbyfloat(provider_key, cost_usd)
        pipe.expire(provider_key, 7200)

        # Per-session spend
        if session_id:
            session_key = f"{self.PREFIX}:session:{session_id}"
            pipe.incrbyfloat(session_key, cost_usd)
            pipe.expire(session_key, 86400)  # 24-hour TTL

        # Per-user daily spend
        if user_id:
            user_key = f"{self.PREFIX}:user:{user_id}:daily:{day_key}"
            pipe.incrbyfloat(user_key, cost_usd)
            pipe.expire(user_key, 172800)  # 48-hour TTL

        results = await pipe.execute()

        # Parse results: global_spend, _, provider_spend, _, [session_spend, _, user_spend, _]
        global_spend = float(results[0])
        idx = 4  # After global + provider (each has incrbyfloat + expire)

        session_spend = 0.0
        if session_id:
            session_spend = float(results[idx])
            idx += 2

        user_spend = 0.0
        if user_id:
            user_spend = float(results[idx])

        # Enforce budgets
        if global_spend >= self._global_hourly_budget:
            raise BudgetExceededError(
                "global_hourly",
                global_spend,
                self._global_hourly_budget,
            )

        if session_id and session_spend >= self._session_budget:
            raise BudgetExceededError(
                f"session:{session_id}",
                session_spend,
                self._session_budget,
            )

        if user_id and user_spend >= self._user_daily_budget:
            raise BudgetExceededError(
                f"user:{user_id}",
                user_spend,
                self._user_daily_budget,
            )

        return {
            "global_hourly": global_spend,
            "session": session_spend,
            "user_daily": user_spend,
        }

    async def get_spend(
        self,
        scope: str = "global",
        identifier: str | None = None,
    ) -> float:
        """Query current spend for a given scope."""
        now = time.time()
        hour_key = time.strftime("%Y%m%d%H", time.gmtime(now))
        day_key = time.strftime("%Y%m%d", time.gmtime(now))

        if scope == "global":
            key = f"{self.PREFIX}:global:hourly:{hour_key}"
        elif scope == "session" and identifier:
            key = f"{self.PREFIX}:session:{identifier}"
        elif scope == "user" and identifier:
            key = f"{self.PREFIX}:user:{identifier}:daily:{day_key}"
        elif scope == "provider" and identifier:
            key = f"{self.PREFIX}:provider:{identifier}:hourly:{hour_key}"
        else:
            return 0.0

        value = await self._redis.get(key)
        return float(value) if value else 0.0

    async def get_stats(self) -> dict[str, Any]:
        """Return a summary of current cost tracking state."""
        now = time.time()
        hour_key = time.strftime("%Y%m%d%H", time.gmtime(now))

        global_spend = await self.get_spend("global")

        # Get per-provider spend
        provider_spends: dict[str, float] = {}
        for provider_name in PROVIDER_CONFIGS:
            spend = await self.get_spend("provider", provider_name)
            if spend > 0:
                provider_spends[provider_name] = round(spend, 4)

        return {
            "global_hourly_spend": round(global_spend, 4),
            "global_hourly_budget": self._global_hourly_budget,
            "budget_utilization_pct": round((global_spend / self._global_hourly_budget) * 100, 1)
            if self._global_hourly_budget > 0
            else 0,
            "provider_spends": provider_spends,
            "hour": hour_key,
        }

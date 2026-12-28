from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import redis.asyncio as aioredis

from .analysis import PastIncident
from .rules import RuleMatch


class HistoricalContextStore:
    """Retrieves past incidents similar to the current situation.

    Similarity is based on matching service name and overlapping rule
    matches. In a production system, you would use embedding-based
    similarity (embed the service state snapshot, search a vector store
    of past incident summaries). The keyword-based approach here is
    simpler and sufficient for demonstrating the pattern.
    """

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def store_incident(self, incident: PastIncident) -> None:
        """Store a resolved incident for future reference."""
        key = f"history:{incident.service}"
        data = json.dumps(
            {
                "service": incident.service,
                "timestamp": incident.timestamp.isoformat(),
                "root_cause": incident.root_cause,
                "resolution": incident.resolution,
                "symptoms": incident.symptoms,
            }
        )
        score = incident.timestamp.timestamp()
        await self._redis.zadd(key, {data: score})

        # Keep 1 year of history
        cutoff = (datetime.now(timezone.utc) - timedelta(days=365)).timestamp()
        await self._redis.zremrangebyscore(key, "-inf", cutoff)

    async def get_similar_incidents(
        self, service: str, rule_matches: list[RuleMatch], limit: int = 5
    ) -> list[PastIncident]:
        """Find past incidents with overlapping symptoms."""
        key = f"history:{service}"
        raw = await self._redis.zrange(key, 0, -1)

        current_symptoms = {m.rule_name for m in rule_matches}
        scored: list[tuple[float, dict]] = []

        for entry in raw:
            data = json.loads(entry)
            past_symptoms = set(data.get("symptoms", []))
            overlap = len(current_symptoms & past_symptoms)
            if overlap > 0:
                score = overlap / max(len(current_symptoms), 1)
                scored.append((score, data))

        scored.sort(key=lambda x: x[0], reverse=True)

        return [
            PastIncident(
                service=d["service"],
                timestamp=datetime.fromisoformat(d["timestamp"]),
                root_cause=d["root_cause"],
                resolution=d["resolution"],
                symptoms=d["symptoms"],
            )
            for _, d in scored[:limit]
        ]

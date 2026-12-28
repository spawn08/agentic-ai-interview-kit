from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import redis.asyncio as aioredis

from .events import Event, EventType


@dataclass
class MetricSummary:
    """Statistical summary of a metric over a time window."""

    name: str
    current: float
    mean: float
    p99: float
    min_val: float
    max_val: float
    sample_count: int
    trend: str  # "stable", "increasing", "decreasing", "spike"


@dataclass
class ServiceState:
    """Complete picture of a service's current operational state.

    This is the primary input to both the rule engine and the LLM reasoner.
    It collapses hundreds of individual events into a structured snapshot
    that fits within an LLM context window.
    """

    service: str
    timestamp: datetime
    metric_summaries: list[MetricSummary] = field(default_factory=list)
    active_alerts: list[dict[str, Any]] = field(default_factory=list)
    recent_deploys: list[dict[str, Any]] = field(default_factory=list)
    active_incidents: list[dict[str, Any]] = field(default_factory=list)
    log_anomalies: list[dict[str, Any]] = field(default_factory=list)
    error_rate_current: float = 0.0
    error_rate_baseline: float = 0.0
    latency_p99_current: float = 0.0
    latency_p99_baseline: float = 0.0
    memory_usage_pct: float = 0.0
    cpu_usage_pct: float = 0.0

    def to_prompt_text(self) -> str:
        """Format state for inclusion in an LLM prompt."""
        lines = [
            f"Service: {self.service}",
            f"Timestamp: {self.timestamp.isoformat()}",
            "",
            "== Metrics ==",
        ]
        for m in self.metric_summaries:
            lines.append(
                f"  {m.name}: current={m.current:.2f} mean={m.mean:.2f} "
                f"p99={m.p99:.2f} trend={m.trend} (n={m.sample_count})"
            )
        lines.append(
            f"  error_rate: {self.error_rate_current:.4f} "
            f"(baseline: {self.error_rate_baseline:.4f})"
        )
        lines.append(
            f"  latency_p99: {self.latency_p99_current:.1f}ms "
            f"(baseline: {self.latency_p99_baseline:.1f}ms)"
        )
        lines.append(f"  memory: {self.memory_usage_pct:.1f}%")
        lines.append(f"  cpu: {self.cpu_usage_pct:.1f}%")

        if self.active_alerts:
            lines.append(f"\n== Active Alerts ({len(self.active_alerts)}) ==")
            for a in self.active_alerts[:10]:
                lines.append(f"  - [{a.get('severity', '?')}] {a.get('title', 'unknown')}")

        if self.recent_deploys:
            lines.append(f"\n== Recent Deploys ({len(self.recent_deploys)}) ==")
            for d in self.recent_deploys[:5]:
                lines.append(
                    f"  - {d.get('version', '?')} at {d.get('timestamp', '?')} "
                    f"by {d.get('author', '?')}"
                )

        if self.active_incidents:
            lines.append(f"\n== Active Incidents ({len(self.active_incidents)}) ==")
            for i in self.active_incidents[:5]:
                lines.append(f"  - [{i.get('severity', '?')}] {i.get('title', 'unknown')}")

        if self.log_anomalies:
            lines.append(f"\n== Log Anomalies ({len(self.log_anomalies)}) ==")
            for la in self.log_anomalies[:5]:
                lines.append(f"  - {la.get('pattern', 'unknown')} (count={la.get('count', 0)})")

        return "\n".join(lines)


class WindowedStateAggregator:
    """Maintains sliding-window state per service in Redis.

    This is the bridge between raw events and LLM reasoning. Instead of
    sending every individual event to the LLM (expensive, noisy), we
    aggregate events into service-level state windows and only invoke
    the LLM when the state becomes interesting (anomaly detected by
    the rule engine).

    Window design:
    - 5-minute window for metrics (detect spikes)
    - 1-hour window for alerts (detect alert storms)
    - 24-hour window for deploys (correlate deploys with issues)
    - 1-hour window for incidents (active incident context)

    Why Redis sorted sets for time windows:
    - O(log N) insert via ZADD
    - O(log N) range query via ZRANGEBYSCORE
    - Automatic ordering by timestamp score
    - ZREMRANGEBYSCORE for window cleanup in a single atomic call
    - Shared across multiple agent instances for horizontal scaling
    """

    WINDOWS: dict[EventType, timedelta] = {
        EventType.METRIC: timedelta(minutes=5),
        EventType.ALERT: timedelta(hours=1),
        EventType.DEPLOY: timedelta(hours=24),
        EventType.INCIDENT: timedelta(hours=1),
        EventType.LOG_ANOMALY: timedelta(hours=1),
    }

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    async def add_event(self, event: Event) -> None:
        """Add an event to the appropriate service window."""
        key = f"events:{event.source}:{event.event_type.value}"
        score = event.timestamp.timestamp()

        # ZADD with the event JSON as the member and timestamp as score
        await self._redis.zadd(key, {event.json_compact(): score})

        # Trim events outside the window
        window = self.WINDOWS[event.event_type]
        cutoff = (datetime.now(timezone.utc) - window).timestamp()
        await self._redis.zremrangebyscore(key, "-inf", cutoff)

        # Set a TTL on the key slightly longer than the window
        # so abandoned keys don't leak memory
        ttl_seconds = int(window.total_seconds() * 1.5)
        await self._redis.expire(key, ttl_seconds)

    async def get_service_state(self, service: str) -> ServiceState:
        """Build a complete snapshot of a service's current state."""
        metrics = await self._get_window_events(service, EventType.METRIC)
        alerts = await self._get_window_events(service, EventType.ALERT)
        deploys = await self._get_window_events(service, EventType.DEPLOY)
        incidents = await self._get_window_events(service, EventType.INCIDENT)
        log_anomalies = await self._get_window_events(service, EventType.LOG_ANOMALY)

        return ServiceState(
            service=service,
            timestamp=datetime.now(timezone.utc),
            metric_summaries=self._summarize_metrics(metrics),
            active_alerts=[e.payload for e in alerts],
            recent_deploys=[e.payload for e in deploys],
            active_incidents=[e.payload for e in incidents],
            log_anomalies=[e.payload for e in log_anomalies],
            error_rate_current=self._latest_metric(metrics, "error_rate"),
            error_rate_baseline=self._baseline_metric(metrics, "error_rate"),
            latency_p99_current=self._latest_metric(metrics, "latency_p99"),
            latency_p99_baseline=self._baseline_metric(metrics, "latency_p99"),
            memory_usage_pct=self._latest_metric(metrics, "memory_usage_pct"),
            cpu_usage_pct=self._latest_metric(metrics, "cpu_usage_pct"),
        )

    async def _get_window_events(self, service: str, event_type: EventType) -> list[Event]:
        """Retrieve all events in the current window for a service."""
        key = f"events:{service}:{event_type.value}"
        window = self.WINDOWS[event_type]
        cutoff = (datetime.now(timezone.utc) - window).timestamp()

        raw_events = await self._redis.zrangebyscore(key, cutoff, "+inf")
        events = []
        for raw in raw_events:
            try:
                events.append(Event.model_validate_json(raw))
            except Exception:
                continue
        return events

    def _summarize_metrics(self, metrics: list[Event]) -> list[MetricSummary]:
        """Compute statistical summaries grouped by metric name."""
        import statistics
        from collections import defaultdict

        grouped: dict[str, list[float]] = defaultdict(list)
        for event in metrics:
            for metric_name, value in event.payload.items():
                if isinstance(value, (int, float)):
                    grouped[metric_name].append(float(value))

        summaries = []
        for name, values in grouped.items():
            if not values:
                continue
            sorted_vals = sorted(values)
            p99_idx = max(0, int(len(sorted_vals) * 0.99) - 1)

            # Trend detection: compare last third to first third
            third = max(1, len(values) // 3)
            first_third_mean = statistics.mean(values[:third])
            last_third_mean = statistics.mean(values[-third:])
            ratio = last_third_mean / first_third_mean if first_third_mean > 0 else 1.0

            if ratio > 2.0:
                trend = "spike"
            elif ratio > 1.3:
                trend = "increasing"
            elif ratio < 0.7:
                trend = "decreasing"
            else:
                trend = "stable"

            summaries.append(
                MetricSummary(
                    name=name,
                    current=values[-1],
                    mean=statistics.mean(values),
                    p99=sorted_vals[p99_idx],
                    min_val=min(values),
                    max_val=max(values),
                    sample_count=len(values),
                    trend=trend,
                )
            )
        return summaries

    @staticmethod
    def _latest_metric(metrics: list[Event], name: str) -> float:
        """Get the most recent value for a named metric."""
        for event in reversed(metrics):
            if name in event.payload:
                return float(event.payload[name])
        return 0.0

    @staticmethod
    def _baseline_metric(metrics: list[Event], name: str) -> float:
        """Compute baseline as the mean of the first half of the window."""
        import statistics

        values = [float(e.payload[name]) for e in metrics if name in e.payload]
        if len(values) < 2:
            return values[0] if values else 0.0
        half = len(values) // 2
        return statistics.mean(values[:half])

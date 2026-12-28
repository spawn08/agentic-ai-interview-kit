from __future__ import annotations

import time
import uuid
from typing import Any

import redis.asyncio as redis
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
)


def configure_telemetry(
    service_name: str = "llm-gateway",
    export_to_console: bool = True,
    otlp_endpoint: str | None = None,
) -> TracerProvider:
    """Configure OpenTelemetry tracing for the gateway.

    In production, set otlp_endpoint to your collector (e.g., Jaeger, Tempo,
    Datadog). The console exporter is useful for local development.
    """
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    if export_to_console:
        console_exporter = ConsoleSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(console_exporter))

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        except ImportError:
            pass  # OTLP exporter not installed

    trace.set_tracer_provider(provider)
    return provider


class GatewayMetrics:
    """Collect and expose gateway metrics.

    This complements OTel tracing with aggregate counters for dashboards.
    Metrics are stored in Redis for cross-worker aggregation.
    """

    PREFIX = "metrics"

    def __init__(self, redis_client: redis.Redis) -> None:
        self._redis = redis_client

    async def record_request(
        self,
        provider: str,
        model: str,
        latency_ms: float,
        cache_hit: bool,
        success: bool,
        hedged: bool = False,
    ) -> None:
        """Record metrics for a single gateway request."""
        hour_key = time.strftime("%Y%m%d%H", time.gmtime())
        pipe = self._redis.pipeline()

        # Total request count
        pipe.hincrby(f"{self.PREFIX}:requests:{hour_key}", "total", 1)
        pipe.hincrby(
            f"{self.PREFIX}:requests:{hour_key}",
            f"provider:{provider}",
            1,
        )
        pipe.hincrby(
            f"{self.PREFIX}:requests:{hour_key}",
            f"model:{model}",
            1,
        )

        if cache_hit:
            pipe.hincrby(f"{self.PREFIX}:requests:{hour_key}", "cache_hits", 1)
        if hedged:
            pipe.hincrby(f"{self.PREFIX}:requests:{hour_key}", "hedged", 1)
        if not success:
            pipe.hincrby(f"{self.PREFIX}:requests:{hour_key}", "failures", 1)

        # Latency histogram (stored as sorted set of latency values)
        pipe.zadd(
            f"{self.PREFIX}:latency:{provider}:{hour_key}",
            {uuid.uuid4().hex[:8]: latency_ms},
        )

        # Expire all keys after 24 hours
        for key_suffix in [
            f"requests:{hour_key}",
            f"latency:{provider}:{hour_key}",
        ]:
            pipe.expire(f"{self.PREFIX}:{key_suffix}", 86400)

        await pipe.execute()

    async def get_summary(self) -> dict[str, Any]:
        """Return a summary of current-hour metrics."""
        hour_key = time.strftime("%Y%m%d%H", time.gmtime())
        key = f"{self.PREFIX}:requests:{hour_key}"

        data = await self._redis.hgetall(key)
        if not data:
            return {"hour": hour_key, "total_requests": 0}

        decoded = {k.decode(): int(v) for k, v in data.items()}
        total = decoded.get("total", 0)
        cache_hits = decoded.get("cache_hits", 0)

        return {
            "hour": hour_key,
            "total_requests": total,
            "cache_hits": cache_hits,
            "cache_hit_rate": round(cache_hits / total, 3) if total > 0 else 0,
            "failures": decoded.get("failures", 0),
            "hedged_requests": decoded.get("hedged", 0),
            "by_provider": {
                k.replace("provider:", ""): v
                for k, v in decoded.items()
                if k.startswith("provider:")
            },
            "by_model": {
                k.replace("model:", ""): v for k, v in decoded.items() if k.startswith("model:")
            },
        }

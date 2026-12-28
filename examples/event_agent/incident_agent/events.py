from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EventType(str, Enum):
    """Categories of infrastructure events the agent processes."""

    METRIC = "metric"  # CPU, memory, latency, error_rate
    ALERT = "alert"  # PagerDuty / OpsGenie alerts
    DEPLOY = "deploy"  # Deployment lifecycle events
    INCIDENT = "incident"  # Incident creation, update, resolution
    LOG_ANOMALY = "log_anomaly"  # Unusual log patterns detected upstream


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class Event(BaseModel):
    """Canonical event schema for all infrastructure events.

    Every event source (Prometheus, PagerDuty, ArgoCD, etc.) is normalized
    into this schema by lightweight adapters before hitting Kafka.
    """

    event_id: str
    event_type: EventType
    source: str  # service name, e.g. "api-gateway"
    timestamp: datetime
    payload: dict[str, Any]  # type-specific data
    severity: Severity = Severity.INFO
    tags: dict[str, str] = Field(default_factory=dict)

    def json_compact(self) -> str:
        """Compact JSON for Redis storage (no whitespace)."""
        return self.model_dump_json()

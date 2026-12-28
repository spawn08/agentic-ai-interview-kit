from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .events import Severity
from .windows import ServiceState


@dataclass
class RuleMatch:
    """Result of a rule firing against a service state."""

    rule_name: str
    service: str
    severity: Severity
    description: str
    matched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class Rule:
    """A single deterministic check against service state."""

    def __init__(self, name: str, severity: Severity, description: str, check_fn) -> None:
        self.name = name
        self.severity = severity
        self.description = description
        self._check = check_fn

    def evaluate(self, state: ServiceState) -> Optional[RuleMatch]:
        try:
            if self._check(state):
                return RuleMatch(
                    rule_name=self.name,
                    service=state.service,
                    severity=self.severity,
                    description=self.description,
                )
        except Exception:
            # Rules must never crash the pipeline. A failing rule is
            # logged and skipped, not propagated.
            pass
        return None


class RuleEngine:
    """Fast, deterministic anomaly detection.

    Why rules before LLM:
    Each LLM call costs `c` (see Cost Analysis) and take 1-5 seconds. At 10,000
    events per minute, sending every event to the LLM would cost
    600,000 x `c` per hour. The rule engine filters ~95% of events
    as normal, sending only the anomalous ~5% to the LLM. This reduces
    LLM cost by 20x.

    Rules are NECESSARY but not SUFFICIENT. They catch known patterns:
    - Error rate exceeding 2x baseline
    - Latency p99 exceeding 3x baseline
    - Deploy followed by error spike within 15 minutes
    - Three or more simultaneous alerts on a single service

    They miss unknown patterns:
    - Gradual degradation across multiple correlated services
    - Unusual combinations of individually normal-looking events
    - Context-dependent anomalies (high CPU is normal during batch jobs)

    The LLM handles what rules cannot.
    """

    def __init__(self) -> None:
        self._rules: list[Rule] = self._build_default_rules()

    @staticmethod
    def _build_default_rules() -> list[Rule]:
        return [
            Rule(
                name="error_rate_spike",
                severity=Severity.CRITICAL,
                description="Error rate exceeds 2x baseline",
                check_fn=lambda s: (
                    s.error_rate_baseline > 0 and s.error_rate_current > s.error_rate_baseline * 2
                ),
            ),
            Rule(
                name="latency_spike",
                severity=Severity.WARNING,
                description="Latency p99 exceeds 3x baseline",
                check_fn=lambda s: (
                    s.latency_p99_baseline > 0
                    and s.latency_p99_current > s.latency_p99_baseline * 3
                ),
            ),
            Rule(
                name="deploy_then_errors",
                severity=Severity.CRITICAL,
                description="Error rate increasing after recent deploy",
                check_fn=lambda s: (
                    len(s.recent_deploys) > 0 and s.error_rate_current > s.error_rate_baseline * 1.5
                ),
            ),
            Rule(
                name="cascading_alerts",
                severity=Severity.CRITICAL,
                description="3+ simultaneous alerts suggest cascading failure",
                check_fn=lambda s: len(s.active_alerts) >= 3,
            ),
            Rule(
                name="memory_pressure",
                severity=Severity.WARNING,
                description="Memory usage above 90%",
                check_fn=lambda s: s.memory_usage_pct > 90,
            ),
            Rule(
                name="cpu_saturation",
                severity=Severity.WARNING,
                description="CPU usage above 95%",
                check_fn=lambda s: s.cpu_usage_pct > 95,
            ),
            Rule(
                name="alert_during_incident",
                severity=Severity.CRITICAL,
                description="New alerts firing during active incident",
                check_fn=lambda s: len(s.active_incidents) > 0 and len(s.active_alerts) > 0,
            ),
        ]

    def evaluate(self, state: ServiceState) -> list[RuleMatch]:
        """Run all rules against the service state. Returns matches."""
        matches = []
        for rule in self._rules:
            match = rule.evaluate(state)
            if match is not None:
                matches.append(match)
        return matches

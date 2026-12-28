from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CircuitState(str, Enum):
    """Circuit breaker states."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:
    """Sliding window circuit breaker for a single LLM provider.

    Why per-provider and not global: if Anthropic is down, OpenAI requests
    should still flow. A global circuit breaker would kill all traffic when
    one provider has issues.

    Why sliding window and not consecutive failures: a provider that fails
    1 out of every 3 requests (33% error rate) should trip the breaker even
    though the failures are not consecutive.
    """

    provider_name: str
    failure_threshold: float = 0.5  # Trip at 50% error rate
    window_seconds: int = 60  # Measure over a 60-second window
    cooldown_seconds: int = 30  # Wait 30s before probing
    min_requests: int = 5  # Need at least 5 requests to evaluate

    # Internal state
    _state: CircuitState = field(default=CircuitState.CLOSED)
    _timestamps_success: list[float] = field(default_factory=list)
    _timestamps_failure: list[float] = field(default_factory=list)
    _opened_at: float = 0.0
    _half_open_request_in_flight: bool = False

    @property
    def state(self) -> CircuitState:
        """Return the current circuit state, transitioning OPEN -> HALF_OPEN
        if the cooldown period has elapsed."""
        if self._state == CircuitState.OPEN:
            elapsed = time.time() - self._opened_at
            if elapsed >= self.cooldown_seconds:
                self._state = CircuitState.HALF_OPEN
                self._half_open_request_in_flight = False
        return self._state

    def allow_request(self) -> bool:
        """Return True if a request should be allowed through."""
        current_state = self.state

        if current_state == CircuitState.CLOSED:
            return True

        if current_state == CircuitState.HALF_OPEN:
            # Allow exactly one probe request
            if not self._half_open_request_in_flight:
                self._half_open_request_in_flight = True
                return True
            return False

        # OPEN state
        return False

    def record_success(self) -> None:
        """Record a successful request."""
        now = time.time()
        self._timestamps_success.append(now)
        self._prune_old_entries(now)

        if self._state == CircuitState.HALF_OPEN:
            # Probe succeeded -- close the circuit
            self._state = CircuitState.CLOSED
            self._half_open_request_in_flight = False
            self._timestamps_failure.clear()

    def record_failure(self) -> None:
        """Record a failed request and potentially trip the circuit."""
        now = time.time()
        self._timestamps_failure.append(now)
        self._prune_old_entries(now)

        if self._state == CircuitState.HALF_OPEN:
            # Probe failed -- reopen the circuit
            self._state = CircuitState.OPEN
            self._opened_at = now
            self._half_open_request_in_flight = False
            return

        # Check if we should trip the circuit
        if self._state == CircuitState.CLOSED:
            total = len(self._timestamps_success) + len(self._timestamps_failure)
            if total >= self.min_requests:
                error_rate = len(self._timestamps_failure) / total
                if error_rate >= self.failure_threshold:
                    self._state = CircuitState.OPEN
                    self._opened_at = now

    def _prune_old_entries(self, now: float) -> None:
        """Remove entries older than the sliding window."""
        cutoff = now - self.window_seconds
        self._timestamps_success = [t for t in self._timestamps_success if t > cutoff]
        self._timestamps_failure = [t for t in self._timestamps_failure if t > cutoff]

    def get_stats(self) -> dict[str, Any]:
        """Return circuit breaker statistics."""
        now = time.time()
        self._prune_old_entries(now)
        total = len(self._timestamps_success) + len(self._timestamps_failure)
        error_rate = len(self._timestamps_failure) / total if total > 0 else 0.0
        return {
            "provider": self.provider_name,
            "state": self.state.value,
            "error_rate": round(error_rate, 3),
            "total_requests_in_window": total,
            "successes_in_window": len(self._timestamps_success),
            "failures_in_window": len(self._timestamps_failure),
        }


class CircuitBreakerRegistry:
    """Manage circuit breakers for all providers."""

    def __init__(self) -> None:
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, provider_name: str) -> CircuitBreaker:
        """Get or create a circuit breaker for the given provider."""
        if provider_name not in self._breakers:
            self._breakers[provider_name] = CircuitBreaker(provider_name=provider_name)
        return self._breakers[provider_name]

    def all_stats(self) -> list[dict[str, Any]]:
        """Return stats for all circuit breakers."""
        return [cb.get_stats() for cb in self._breakers.values()]

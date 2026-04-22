"""Named circuit breaker collection (F-M1)."""
from __future__ import annotations
from app.lib.agent.circuit_breaker import CircuitBreaker


class BreakerBox:
    """Lazily-created collection of named circuit breakers."""

    def __init__(self, *, max_consecutive: int = 3, max_total: int = 10):
        self._max_consecutive = max_consecutive
        self._max_total = max_total
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, name: str) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(
                max_consecutive=self._max_consecutive,
                max_total=self._max_total,
            )
        return self._breakers[name]

    def any_tripped(self) -> bool:
        return any(b.should_stop() for b in self._breakers.values())

    @property
    def names(self) -> set[str]:
        return set(self._breakers.keys())

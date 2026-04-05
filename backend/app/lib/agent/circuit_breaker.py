"""Circuit breaker for preventing runaway retry loops (P4)."""
from dataclasses import dataclass


@dataclass
class CircuitBreaker:
    """Immutable-style circuit breaker tracking consecutive and total failures."""

    max_consecutive: int = 3
    max_total: int = 10
    consecutive_failures: int = 0
    total_failures: int = 0

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        self.total_failures += 1

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def should_stop(self) -> bool:
        return (
            self.consecutive_failures >= self.max_consecutive
            or self.total_failures >= self.max_total
        )

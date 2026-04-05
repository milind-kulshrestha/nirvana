# backend/tests/test_circuit_breaker.py
from app.lib.agent.circuit_breaker import CircuitBreaker


def test_initial_state():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    assert not cb.should_stop()
    assert cb.consecutive_failures == 0
    assert cb.total_failures == 0


def test_consecutive_failures_trip():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    cb.record_failure()
    cb.record_failure()
    cb.record_failure()
    assert cb.should_stop()


def test_success_resets_consecutive():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    cb.record_failure()
    cb.record_failure()
    cb.record_success()
    assert cb.consecutive_failures == 0
    assert cb.total_failures == 2
    assert not cb.should_stop()


def test_total_failures_trip():
    cb = CircuitBreaker(max_consecutive=3, max_total=5)
    for _ in range(5):
        cb.record_failure()
        cb.record_success()  # reset consecutive each time
    # 5 total failures, 0 consecutive
    assert cb.should_stop()

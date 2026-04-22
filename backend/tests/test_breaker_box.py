"""Tests for BreakerBox — named circuit breakers per concern (F-M1)."""
import pytest
from app.lib.agent.breaker_box import BreakerBox


class TestBreakerBox:
    def test_get_creates_breaker_on_first_access(self):
        box = BreakerBox()
        b = box.get("tool")
        assert b is not None
        assert b.consecutive_failures == 0

    def test_get_returns_same_instance(self):
        box = BreakerBox()
        b1 = box.get("tool")
        b2 = box.get("tool")
        assert b1 is b2

    def test_independent_breakers(self):
        box = BreakerBox()
        tool_b = box.get("tool")
        perm_b = box.get("permission")
        tool_b.record_failure()
        assert tool_b.consecutive_failures == 1
        assert perm_b.consecutive_failures == 0

    def test_any_tripped_returns_true_when_one_trips(self):
        box = BreakerBox(max_consecutive=2, max_total=5)
        b = box.get("tool")
        b.record_failure()
        b.record_failure()
        assert box.any_tripped() is True

    def test_any_tripped_false_when_none_tripped(self):
        box = BreakerBox()
        box.get("tool").record_success()
        assert box.any_tripped() is False

    def test_custom_thresholds(self):
        box = BreakerBox(max_consecutive=1, max_total=2)
        b = box.get("test")
        b.record_failure()
        assert b.should_stop() is True

    def test_names_lists_registered_breakers(self):
        box = BreakerBox()
        box.get("tool")
        box.get("permission")
        assert set(box.names) == {"tool", "permission"}

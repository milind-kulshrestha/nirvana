import logging
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.circuit_breaker import CircuitBreaker
from app.lib.agent.llm_retry import (
    nonstream_completion_with_retry,
    retry_after_seconds,
    retry_backoff_seconds,
)


def test_jittered_backoff_is_deterministic(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_BACKOFF_SECONDS", "1")
    monkeypatch.setenv("LLM_RETRY_MAX_BACKOFF_SECONDS", "10")

    with patch("app.lib.agent.llm_retry.random.uniform", return_value=0.25) as jitter:
        assert retry_backoff_seconds(Exception("transient"), attempt=1) == 1.25

    jitter.assert_called_once_with(0.0, 0.25)


def test_jittered_backoff_is_bounded(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_BACKOFF_SECONDS", "4")
    monkeypatch.setenv("LLM_RETRY_MAX_BACKOFF_SECONDS", "5")

    with patch("app.lib.agent.llm_retry.random.uniform", return_value=2.0):
        assert retry_backoff_seconds(Exception("transient"), attempt=2) == 5.0


def test_retry_after_supports_http_date():
    error = Exception("limited")
    response = MagicMock()
    response.headers = {"Retry-After": "Sat, 15 Aug 2026 12:00:05 GMT"}
    error.response = response

    assert retry_after_seconds(
        error, now=datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)
    ) == pytest.approx(5.0)


@pytest.mark.asyncio
async def test_shared_breaker_trips_on_cumulative_cross_call_failures(monkeypatch):
    """A breaker threaded through the turn bounds cumulative spend across calls.

    Per #252/#240: a fresh per-call breaker never accumulates state, so nothing
    stops a turn from burning the full retry budget on call after call (C117 ran
    20 calls for $6.09). When the same breaker is shared, its cumulative failure
    count trips the circuit and later calls stop retrying immediately.
    """
    monkeypatch.setenv("LLM_RETRY_COUNT", "5")
    monkeypatch.setenv("LLM_RETRY_BACKOFF_SECONDS", "0")
    monkeypatch.setenv("LLM_RETRY_MAX_BACKOFF_SECONDS", "0")

    # Trips on the 3rd cumulative failure regardless of consecutive resets.
    breaker = CircuitBreaker(max_consecutive=99, max_total=3)
    attempts = 0

    async def always_fails(**_kwargs):
        nonlocal attempts
        attempts += 1
        raise ConnectionError("boom")

    logger = logging.getLogger("test")

    # First call: retries until cumulative failures hit max_total=3, then stops.
    with pytest.raises(ConnectionError):
        await nonstream_completion_with_retry(
            always_fails, {}, logger=logger, operation="t", breaker=breaker
        )
    assert breaker.should_stop()
    first_call_attempts = attempts

    # Second call in the same turn: breaker is already tripped, so it makes a
    # single attempt and gives up — no fresh retry budget.
    with pytest.raises(ConnectionError):
        await nonstream_completion_with_retry(
            always_fails, {}, logger=logger, operation="t", breaker=breaker
        )
    assert attempts == first_call_attempts + 1


def test_classify_failure_treats_http_402_as_auth_config():
    """HTTP 402 (OpenRouter out-of-credit) must classify as AUTH_CONFIG, not MALFORMED (C223)."""
    from app.lib.agent.llm_retry import FailureClass, classify_failure, user_message

    class _FakePaymentError(Exception):
        status_code = 402

    err = _FakePaymentError("Insufficient credits")
    failure_class = classify_failure(err)
    assert failure_class is FailureClass.AUTH_CONFIG
    msg, action = user_message(failure_class, err, "openrouter/openai/gpt-6-astra")
    assert "credit" in msg
    assert action == "settings"


def test_classify_failure_reads_nested_response_status_code():
    """Errors that attach status_code on .response still classify accurately."""
    from types import SimpleNamespace
    from app.lib.agent.llm_retry import FailureClass, classify_failure

    err = RuntimeError("payment required")
    err.response = SimpleNamespace(status_code=402)
    assert classify_failure(err) is FailureClass.AUTH_CONFIG


def test_log_attempt_records_secret_free_error_type_and_status_code():
    """llm_attempt telemetry includes class name and HTTP status, never raw message/secrets."""
    from app.lib.agent.llm_retry import FailureClass, log_attempt

    class _ProviderError(Exception):
        status_code = 402

    turn_log = MagicMock()
    err = _ProviderError("Bearer sk-or-v1-super-secret-token rejected")
    log_attempt(
        logging.getLogger("test"),
        attempt=1,
        failure_class=FailureClass.AUTH_CONFIG,
        backoff_seconds=None,
        data_started=False,
        outcome="failed",
        turn_log=turn_log,
        error=err,
    )

    turn_log.log_context_event.assert_called_once()
    args, kwargs = turn_log.log_context_event.call_args
    assert args == ("llm_attempt",)
    assert kwargs["error_type"] == "_ProviderError"
    assert kwargs["status_code"] == 402
    assert "sk-or-v1-super-secret-token" not in str(kwargs)


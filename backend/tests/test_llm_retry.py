from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.llm_retry import retry_after_seconds, retry_backoff_seconds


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

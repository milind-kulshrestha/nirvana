from unittest.mock import MagicMock, patch

import pytest

from app.config import Settings


@pytest.mark.parametrize(
    ("property_name", "env_name", "config_key", "config_value"),
    [
        (
            "LLM_CONNECTION_TIMEOUT_SECONDS",
            "LLM_CONNECTION_TIMEOUT_SECONDS",
            "llm_connection_timeout_seconds",
            7.5,
        ),
        (
            "LLM_OVERALL_TIMEOUT_SECONDS",
            "LLM_OVERALL_TIMEOUT_SECONDS",
            "llm_overall_timeout_seconds",
            90.0,
        ),
        ("LLM_RETRY_COUNT", "LLM_RETRY_COUNT", "llm_retry_count", 4),
        (
            "LLM_RETRY_BACKOFF_SECONDS",
            "LLM_RETRY_BACKOFF_SECONDS",
            "llm_retry_backoff_seconds",
            1.25,
        ),
        (
            "LLM_RETRY_MAX_BACKOFF_SECONDS",
            "LLM_RETRY_MAX_BACKOFF_SECONDS",
            "llm_retry_max_backoff_seconds",
            8.0,
        ),
    ],
)
def test_llm_settings_resolve_config_when_env_absent(
    monkeypatch, property_name, env_name, config_key, config_value
):
    monkeypatch.delenv(env_name, raising=False)
    manager = MagicMock()
    manager.get.side_effect = lambda key, default: (
        config_value if key == config_key else default
    )

    with patch("app.config._get_config_manager", return_value=manager):
        assert getattr(Settings(), property_name) == config_value


@pytest.mark.parametrize(
    ("property_name", "env_name", "env_value", "expected"),
    [
        (
            "LLM_CONNECTION_TIMEOUT_SECONDS",
            "LLM_CONNECTION_TIMEOUT_SECONDS",
            "6.5",
            6.5,
        ),
        ("LLM_OVERALL_TIMEOUT_SECONDS", "LLM_OVERALL_TIMEOUT_SECONDS", "80", 80.0),
        ("LLM_RETRY_COUNT", "LLM_RETRY_COUNT", "3", 3),
        ("LLM_RETRY_BACKOFF_SECONDS", "LLM_RETRY_BACKOFF_SECONDS", "0.75", 0.75),
        (
            "LLM_RETRY_MAX_BACKOFF_SECONDS",
            "LLM_RETRY_MAX_BACKOFF_SECONDS",
            "6",
            6.0,
        ),
    ],
)
def test_llm_settings_env_overrides_config(
    monkeypatch, property_name, env_name, env_value, expected
):
    monkeypatch.setenv(env_name, env_value)
    manager = MagicMock()
    manager.get.return_value = 999

    with patch("app.config._get_config_manager", return_value=manager):
        assert getattr(Settings(), property_name) == expected

    manager.get.assert_not_called()

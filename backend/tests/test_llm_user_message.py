"""LLM failures reach the user in plain language with a next step (C190).

C190: the OpenRouter key was rejected (401). The canvas showed nothing and the
only text anywhere was "LLM request failed (auth/config)."
"""

from types import SimpleNamespace

from app.lib.agent.llm_retry import FailureClass, user_message


def _err(status):
    return SimpleNamespace(status_code=status)


def test_rejected_key_names_provider_and_settings():
    msg, action = user_message(
        FailureClass.AUTH_CONFIG, _err(401), "openrouter/anthropic/claude-sonnet-4.6"
    )
    assert "OpenRouter API key was rejected" in msg
    assert "Settings" in msg
    assert action == "settings"


def test_out_of_credit():
    msg, action = user_message(FailureClass.AUTH_CONFIG, _err(402), "openrouter/x")
    assert "credit" in msg and action == "settings"


def test_unknown_model():
    msg, action = user_message(FailureClass.AUTH_CONFIG, _err(404), "openrouter/nope")
    assert "openrouter/nope" in msg and "another model" in msg
    assert action is None


def test_rate_limit_and_outage_and_timeout():
    assert "rate-limiting" in user_message(FailureClass.RATE_LIMIT, _err(429), "anthropic/x")[0]
    assert "Anthropic" in user_message(FailureClass.PROVIDER_5XX, _err(503), "anthropic/x")[0]
    assert "stopped responding" in user_message(FailureClass.TIMEOUT, None, "openrouter/x")[0]

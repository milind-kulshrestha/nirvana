import pytest
from unittest.mock import patch


def test_estimate_tokens_uses_litellm():
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")

    with patch("app.lib.agent.scratchpad.litellm") as mock_litellm:
        mock_litellm.token_counter.return_value = 42
        result = sp.estimate_tokens(
            "system prompt", "query", model="anthropic/claude-sonnet-4-6"
        )
        mock_litellm.token_counter.assert_called_once()
        assert result == 42


def test_estimate_tokens_fallback_on_error():
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")

    with patch("app.lib.agent.scratchpad.litellm") as mock_litellm:
        mock_litellm.token_counter.side_effect = Exception("tokenizer unavailable")
        result = sp.estimate_tokens("hello", "world", model="unknown-model")
        # Should fall back to chars/3.5 estimate
        assert isinstance(result, int)
        assert result > 0


def test_estimate_tokens_counts_prior_messages_and_tools():
    """Budget must reflect the full outgoing payload — prior turns + tool schemas (#230)."""
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")
    prior = [
        {"role": "user", "content": "earlier"},
        {"role": "assistant", "content": "reply"},
    ]
    tools = [{"type": "function", "function": {"name": "save_view", "parameters": {}}}]

    with patch("app.lib.agent.scratchpad.litellm") as mock_litellm:
        mock_litellm.token_counter.return_value = 99
        sp.estimate_tokens(
            "system prompt",
            "query",
            model="anthropic/claude-sonnet-4-6",
            prior_messages=prior,
            tools=tools,
        )
        _, kwargs = mock_litellm.token_counter.call_args
        assert kwargs["tools"] == tools
        # Prior messages sit between the system prompt and the current user turn.
        contents = [m["content"] for m in kwargs["messages"]]
        assert "earlier" in contents and "reply" in contents


def test_estimate_tokens_fallback_includes_prior_and_tools():
    """Fallback estimate grows with prior messages + tool schemas, not just system+query."""
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")
    with patch("app.lib.agent.scratchpad.litellm") as mock_litellm:
        mock_litellm.token_counter.side_effect = Exception("unavailable")
        bare = sp.estimate_tokens("sys", "q", model="unknown-model")
        full = sp.estimate_tokens(
            "sys",
            "q",
            model="unknown-model",
            prior_messages=[{"role": "user", "content": "x" * 100}],
            tools=[{"name": "t", "schema": "y" * 100}],
        )
        assert full > bare

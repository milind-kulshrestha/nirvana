import pytest
from unittest.mock import patch


def test_estimate_tokens_uses_litellm():
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")

    with patch("app.lib.agent.scratchpad.litellm") as mock_litellm:
        mock_litellm.token_counter.return_value = 42
        result = sp.estimate_tokens("system prompt", "query", model="anthropic/claude-sonnet-4-6")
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

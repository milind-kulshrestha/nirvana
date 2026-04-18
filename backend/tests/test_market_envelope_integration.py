"""Integration tests for market tool envelope wrapping (F-C2)."""
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

from app.lib.agent.builtin_tools import handle_get_quote
from app.lib.agent.tool_protocol import ToolContext


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


class TestGetQuoteEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope_with_meta(self, ctx):
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote, \
             patch("app.lib.agent.builtin_tools.get_ma_200") as mock_ma, \
             patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=datetime.now(timezone.utc)):
            mock_quote.return_value = {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}
            mock_ma.return_value = 145.0

            result = await handle_get_quote({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["data"]["price"] == 150.0
        assert output["data"]["ma_200"] == 145.0
        assert output["meta"]["symbol"] == "AAPL"
        assert output["meta"]["source"] == "fmp"
        assert output["meta"]["ttl_seconds"] == 900
        assert output["meta"]["is_stale"] is False

    @pytest.mark.asyncio
    async def test_stale_quote_flagged(self, ctx):
        old_time = datetime.now(timezone.utc) - timedelta(minutes=20)
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote, \
             patch("app.lib.agent.builtin_tools.get_ma_200") as mock_ma, \
             patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=old_time):
            mock_quote.return_value = {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}
            mock_ma.return_value = 145.0

            result = await handle_get_quote({"symbol": "AAPL"}, ctx)

        assert result.output["meta"]["is_stale"] is True

    @pytest.mark.asyncio
    async def test_error_not_wrapped(self, ctx):
        """Errors should NOT be wrapped in an envelope."""
        from app.lib.openbb import SymbolNotFoundError
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote:
            mock_quote.side_effect = SymbolNotFoundError("FAKE not found")

            result = await handle_get_quote({"symbol": "FAKE"}, ctx)

        assert result.is_error
        assert result.output is None

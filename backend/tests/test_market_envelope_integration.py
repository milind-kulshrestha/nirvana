"""Integration tests for market tool envelope wrapping (F-C2)."""
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

from app.lib.agent.builtin_tools import (
    handle_get_quote,
    handle_get_price_history,
    handle_get_watchlist_items,
    handle_get_portfolio_positions,
    handle_get_etf_snapshot,
    handle_get_etf_holdings,
)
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


class TestGetPriceHistoryEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        with patch("app.lib.agent.builtin_tools.get_history") as mock_hist, \
             patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=datetime.now(timezone.utc)):
            mock_hist.return_value = [
                {"date": "2026-01-01", "close": 150.0},
                {"date": "2026-01-02", "close": 151.0},
            ]
            result = await handle_get_price_history({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["symbol"] == "AAPL"
        assert len(output["data"]["data"]) == 2
        assert output["data"]["count"] == 2


class TestGetWatchlistItemsEnvelope:
    @pytest.mark.asyncio
    async def test_items_include_meta(self, ctx):
        mock_wl = MagicMock()
        mock_wl.items = [MagicMock(symbol="AAPL"), MagicMock(symbol="MSFT")]

        ctx.db.query.return_value.filter.return_value.first.return_value = mock_wl

        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote, \
             patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=datetime.now(timezone.utc)):
            mock_quote.return_value = {"price": 150.0, "change": 1.0, "change_percent": 0.5, "volume": 100}

            result = await handle_get_watchlist_items({"watchlist_id": 1}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert len(output["data"]) == 2
        assert output["meta"]["symbol"] == "watchlist"

    @pytest.mark.asyncio
    async def test_watchlist_not_found_not_wrapped(self, ctx):
        ctx.db.query.return_value.filter.return_value.first.return_value = None
        result = await handle_get_watchlist_items({"watchlist_id": 999}, ctx)
        assert result.is_error


class TestGetEtfSnapshotEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        with patch("app.lib.market_cache.get_etf_snapshot") as mock_snap:
            mock_snap.return_value = {"groups": {}, "built_at": "2026-04-18T12:00:00"}
            result = await handle_get_etf_snapshot({}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["source"] == "cache"

    @pytest.mark.asyncio
    async def test_empty_snapshot_not_wrapped(self, ctx):
        with patch("app.lib.market_cache.get_etf_snapshot") as mock_snap:
            mock_snap.return_value = None
            result = await handle_get_etf_snapshot({}, ctx)

        # Empty snapshot returns raw message, not envelope
        assert not result.is_error
        assert result.output.get("message") is not None


class TestGetEtfHoldingsEnvelope:
    @pytest.mark.asyncio
    async def test_cached_returns_envelope(self, ctx):
        with patch("app.lib.market_cache.get_etf_holdings") as mock_hold:
            mock_hold.return_value = [{"symbol": "AAPL", "weight": 6.5}]
            result = await handle_get_etf_holdings({"symbol": "SPY"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["symbol"] == "SPY"


class TestGetPortfolioPositionsEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        mock_pos = MagicMock()
        mock_pos.account_number = "123"
        mock_pos.account_name = "Brokerage"
        mock_pos.symbol = "AAPL"
        mock_pos.description = "Apple Inc"
        mock_pos.position_type = "EQUITY"
        mock_pos.quantity = 10
        mock_pos.cost_basis_total = 1400.0
        mock_pos.avg_cost_basis = 140.0
        mock_pos.current_value = 1500.0

        ctx.db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [mock_pos]
        # Also handle the no-filter path
        ctx.db.query.return_value.order_by.return_value.all.return_value = [mock_pos]

        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote:
            mock_quote.return_value = {"price": 155.0}

            result = await handle_get_portfolio_positions({"account_number": "123"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["symbol"] == "portfolio"
        assert output["data"]["count"] == 1

    @pytest.mark.asyncio
    async def test_empty_portfolio_not_wrapped(self, ctx):
        ctx.db.query.return_value.filter.return_value.order_by.return_value.all.return_value = []
        ctx.db.query.return_value.order_by.return_value.all.return_value = []

        result = await handle_get_portfolio_positions({}, ctx)
        assert not result.is_error
        # Empty portfolio returns raw message
        assert "positions" in result.output
        assert result.output["positions"] == []

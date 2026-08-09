"""Integration tests for agent-tool envelope shape (F-C2).

Agent tool handlers now consume envelopes from ``app.lib.market_data`` and
either pass them through or compose them. These tests verify the envelope
shape that handlers surface to the agent.
"""

import pytest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

from app.lib.agent.builtin_tools import (
    handle_get_quote,
    handle_get_price_history,
    handle_get_watchlist_items,
    handle_get_portfolio_positions,
    handle_get_portfolio,
    handle_get_etf_snapshot,
    handle_get_etf_holdings,
)
from app.lib.agent.tool_protocol import ToolContext


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


def _envelope(data, *, symbol="AAPL", source="yfinance", ttl=900, is_stale=False):
    return {
        "data": data,
        "meta": {
            "symbol": symbol,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "ttl_seconds": ttl,
            "is_stale": is_stale,
        },
    }


def _failure_envelope(symbol="FAKE", err="not found", err_class="SymbolNotFoundError"):
    return {
        "data": None,
        "meta": {
            "symbol": symbol,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "source": "unavailable",
            "ttl_seconds": 0,
            "is_stale": True,
            "error": err,
            "error_class": err_class,
        },
    }


class TestGetQuoteEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope_with_meta(self, ctx):
        quote_env = _envelope(
            {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1_000_000}
        )
        ma_env = _envelope(145.0, ttl=86400)
        with (
            patch(
                "app.lib.agent.builtin_tools.market_data.get_quote",
                return_value=quote_env,
            ),
            patch(
                "app.lib.agent.builtin_tools.market_data.get_ma_200",
                return_value=ma_env,
            ),
        ):
            result = await handle_get_quote({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert output["data"]["price"] == 150.0
        assert output["data"]["ma_200"] == 145.0
        assert output["meta"]["symbol"] == "AAPL"
        assert output["meta"]["source"] == "yfinance"
        assert output["meta"]["is_stale"] is False

    @pytest.mark.asyncio
    async def test_stale_envelope_passed_through(self, ctx):
        quote_env = _envelope(
            {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1_000_000},
            is_stale=True,
        )
        ma_env = _envelope(145.0, ttl=86400)
        with (
            patch(
                "app.lib.agent.builtin_tools.market_data.get_quote",
                return_value=quote_env,
            ),
            patch(
                "app.lib.agent.builtin_tools.market_data.get_ma_200",
                return_value=ma_env,
            ),
        ):
            result = await handle_get_quote({"symbol": "AAPL"}, ctx)
        assert result.output["meta"]["is_stale"] is True

    @pytest.mark.asyncio
    async def test_failure_envelope_becomes_tool_error(self, ctx):
        """A failure envelope from market_data surfaces as ToolResult.error."""
        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_failure_envelope(err="FAKE not found"),
        ):
            result = await handle_get_quote({"symbol": "FAKE"}, ctx)
        assert result.is_error
        assert result.output is None
        assert "FAKE not found" in result.error


class TestGetPriceHistoryEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        rows = [
            {"date": "2026-01-01", "close": 150.0},
            {"date": "2026-01-02", "close": 151.0},
        ]
        with patch(
            "app.lib.agent.builtin_tools.market_data.get_history",
            return_value=_envelope(rows, ttl=3600),
        ):
            result = await handle_get_price_history({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert output["meta"]["symbol"] == "AAPL"
        assert len(output["data"]["data"]) == 2
        assert output["data"]["count"] == 2


class TestGetWatchlistItemsEnvelope:
    @pytest.mark.asyncio
    async def test_items_include_meta(self, ctx):
        mock_wl = MagicMock()
        mock_wl.items = [MagicMock(symbol="AAPL"), MagicMock(symbol="MSFT")]
        ctx.db.query.return_value.filter.return_value.first.return_value = mock_wl

        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_envelope(
                {"price": 150.0, "change": 1.0, "change_percent": 0.5, "volume": 100}
            ),
        ):
            result = await handle_get_watchlist_items({"watchlist_id": 1}, ctx)

        assert not result.is_error
        output = result.output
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
        assert output["meta"]["source"] == "cache"

    @pytest.mark.asyncio
    async def test_empty_snapshot_not_wrapped(self, ctx):
        with patch("app.lib.market_cache.get_etf_snapshot") as mock_snap:
            mock_snap.return_value = None
            result = await handle_get_etf_snapshot({}, ctx)
        assert not result.is_error
        assert result.output.get("message") is not None


class TestGetEtfHoldingsEnvelope:
    @pytest.mark.asyncio
    async def test_cached_returns_envelope(self, ctx):
        with patch("app.lib.market_cache.get_etf_holdings") as mock_hold:
            mock_hold.return_value = [{"symbol": "AAPL", "weight": 6.5}]
            result = await handle_get_etf_holdings({"symbol": "SPY"}, ctx)
        assert not result.is_error
        assert result.output["meta"]["symbol"] == "SPY"


def _mock_position(number, name, acct_type, symbol):
    pos = MagicMock()
    pos.account_number = number
    pos.account_name = name
    pos.account_type = acct_type
    pos.symbol = symbol
    pos.description = f"{symbol} Inc"
    pos.position_type = "EQUITY"
    pos.quantity = 10
    pos.cost_basis_total = 1400.0
    pos.avg_cost_basis = 140.0
    pos.current_value = 1500.0
    pos.today_gain_loss_dollar = 5.0
    return pos


class TestGetPortfolioPositionsEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        mock_pos = _mock_position("123", "Brokerage", "Individual", "AAPL")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [mock_pos]

        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_envelope({"price": 155.0}),
        ):
            result = await handle_get_portfolio_positions(
                {"account_number": "123"}, ctx
            )

        assert not result.is_error
        output = result.output
        assert output["meta"]["symbol"] == "portfolio"
        assert output["data"]["count"] == 1
        assert output["data"]["accounts"][0]["type"] == "Individual"
        assert output["data"]["positions"][0]["account_type"] == "Individual"

    @pytest.mark.asyncio
    async def test_filter_by_account_name_fuzzy(self, ctx):
        roth = _mock_position("R1", "John Roth IRA", "Roth IRA", "AAPL")
        ind = _mock_position("I1", "Brokerage", "Individual", "MSFT")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [roth, ind]

        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_envelope({"price": 155.0}),
        ):
            result = await handle_get_portfolio_positions(
                {"account_name": "my roth"}, ctx
            )

        assert not result.is_error
        positions = result.output["data"]["positions"]
        assert {p["account_number"] for p in positions} == {"R1"}

    @pytest.mark.asyncio
    async def test_filter_by_account_type(self, ctx):
        roth = _mock_position("R1", "John Roth IRA", "Roth IRA", "AAPL")
        ind = _mock_position("I1", "Brokerage", "Individual", "MSFT")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [roth, ind]

        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_envelope({"price": 155.0}),
        ):
            result = await handle_get_portfolio_positions(
                {"account_type": "Individual"}, ctx
            )

        positions = result.output["data"]["positions"]
        assert {p["account_number"] for p in positions} == {"I1"}

    @pytest.mark.asyncio
    async def test_no_match_returns_available_accounts(self, ctx):
        roth = _mock_position("R1", "John Roth IRA", "Roth IRA", "AAPL")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [roth]

        result = await handle_get_portfolio_positions({"account_type": "401(k)"}, ctx)
        assert not result.is_error
        assert "No account matched" in result.output["message"]
        assert result.output["available_accounts"][0]["number"] == "R1"

    @pytest.mark.asyncio
    async def test_empty_portfolio_not_wrapped(self, ctx):
        ctx.db.query.return_value.order_by.return_value.all.return_value = []
        result = await handle_get_portfolio_positions({}, ctx)
        assert not result.is_error
        assert result.output["positions"] == []


class TestGetPortfolioSingleRead:
    """#221: one get_portfolio read returns positions + summary in one wrapped
    payload (no operation param), folding the two legacy portfolio reads."""

    @pytest.mark.asyncio
    async def test_single_read_returns_positions_and_summary(self, ctx):
        # Multi-account portfolio: each account holds one position.
        ind = _mock_position("A1", "Brokerage", "Individual", "AAPL")
        roth = _mock_position("B2", "John Roth IRA", "Roth IRA", "MSFT")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [ind, roth]

        with patch(
            "app.lib.agent.builtin_tools.market_data.get_quote",
            return_value=_envelope({"price": 155.0}),
        ):
            result = await handle_get_portfolio({}, ctx)

        assert not result.is_error
        # Wrapped once, as the merged portfolio read.
        assert result.output["meta"]["symbol"] == "portfolio"
        data = result.output["data"]

        # positions: live-quoted per-position rows (from the positions handler).
        assert len(data["positions"]) == 2
        assert {p["account_number"] for p in data["positions"]} == {"A1", "B2"}
        assert data["positions"][0]["live_price"] == 155.0

        # accounts: the distinct account list.
        assert {a["number"] for a in data["accounts"]} == {"A1", "B2"}

        # summary: grand totals + per-account P&L (stored DB values). Each
        # account: value 1500, cost 1400 -> pnl 100, day 5. Two accounts:
        summary = data["summary"]
        assert summary["total_value"] == 3000.0
        assert summary["total_pnl"] == 200.0
        assert summary["day_gain_loss"] == 10.0
        assert len(summary["accounts"]) == 2

    @pytest.mark.asyncio
    async def test_resolves_account_filter_once(self, ctx):
        """Criterion: filters resolved once, not once per legacy handler."""
        from app.lib.agent import builtin_tools

        ind = _mock_position("A1", "Brokerage", "Individual", "AAPL")
        roth = _mock_position("B2", "John Roth IRA", "Roth IRA", "MSFT")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [ind, roth]

        with (
            patch(
                "app.lib.agent.builtin_tools.market_data.get_quote",
                return_value=_envelope({"price": 155.0}),
            ),
            patch.object(
                builtin_tools,
                "_resolve_account_filter",
                wraps=builtin_tools._resolve_account_filter,
            ) as spy,
        ):
            result = await handle_get_portfolio({"account_name": "roth"}, ctx)

        assert spy.call_count == 1
        data = result.output["data"]
        # The single resolve flows to both slices: only the Roth account survives.
        assert {p["account_number"] for p in data["positions"]} == {"B2"}
        assert {a["account_number"] for a in data["summary"]["accounts"]} == {"B2"}

    @pytest.mark.asyncio
    async def test_empty_portfolio_message(self, ctx):
        ctx.db.query.return_value.order_by.return_value.all.return_value = []
        result = await handle_get_portfolio({}, ctx)
        assert not result.is_error
        assert result.output["positions"] == []
        assert "Import a brokerage CSV" in result.output["message"]

    @pytest.mark.asyncio
    async def test_no_account_match_message(self, ctx):
        roth = _mock_position("R1", "John Roth IRA", "Roth IRA", "AAPL")
        ctx.db.query.return_value.order_by.return_value.all.return_value = [roth]
        result = await handle_get_portfolio({"account_type": "401(k)"}, ctx)
        assert not result.is_error
        assert "No account matched" in result.output["message"]
        assert result.output["available_accounts"][0]["number"] == "R1"

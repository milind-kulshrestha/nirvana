"""Agent tools: search_prediction_markets / get_prediction_market (#140)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.builtin_tools import (
    RENDER_HINTS,
    build_builtin_registry,
    handle_get_prediction_market,
    handle_search_prediction_markets,
)
from app.lib.agent.tool_protocol import ToolClassification, ToolContext


@pytest.fixture
def ctx():
    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


_MARKET = {
    "platform": "polymarket",
    "market_id": "512329",
    "question": "Will the Fed cut rates in September?",
    "status": "active",
    "yes_mid": 0.65,
    "yes_bid": 0.64,
    "yes_ask": 0.66,
    "volume_24h": 2345.6,
    "liquidity": 50000.0,
    "close_time": "2026-09-30T00:00:00+00:00",
    "url": "https://polymarket.com/market/fed-cut-september",
}


def _env(data, error=None):
    meta = {
        "symbol": "x",
        "source": "polymarket",
        "ttl_seconds": 300,
        "is_stale": False,
    }
    if error:
        meta["error"] = error
        meta["error_class"] = "ProviderError"
    return {"data": data, "meta": meta}


class TestRegistry:
    def test_tools_registered_as_read(self):
        reg = build_builtin_registry()
        for name in ("search_prediction_markets", "get_prediction_market"):
            tool = reg.get(name)
            assert tool is not None, f"Missing tool: {name}"
            assert tool.classification == ToolClassification.READ

    def test_render_hints(self):
        assert RENDER_HINTS["search_prediction_markets"] == "table"

    def test_query_market_data_description_lists_new_tables(self):
        from app.lib.agent.tools import TOOL_DEFINITIONS

        desc = next(d for d in TOOL_DEFINITIONS if d["name"] == "query_market_data")[
            "description"
        ]
        assert "prediction_market_snapshots" in desc


class TestSearchPredictionMarkets:
    @pytest.mark.asyncio
    async def test_happy_path(self, ctx):
        with patch(
            "app.lib.agent.builtin_tools.prediction_markets.get_markets",
            return_value=_env([_MARKET]),
        ) as mock_get:
            result = await handle_search_prediction_markets(
                {"query": "fed", "platform": "polymarket"}, ctx
            )
        assert result.error is None
        assert result.output["data"][0]["question"] == _MARKET["question"]
        mock_get.assert_called_once_with(
            platform="polymarket", status="active", query="fed", limit=20
        )

    @pytest.mark.asyncio
    async def test_defaults_to_both_platforms(self, ctx):
        with patch(
            "app.lib.agent.builtin_tools.prediction_markets.get_markets",
            return_value=_env([_MARKET]),
        ) as mock_get:
            await handle_search_prediction_markets({}, ctx)
        assert mock_get.call_args.kwargs["platform"] is None

    @pytest.mark.asyncio
    async def test_failure_envelope_becomes_tool_error(self, ctx):
        with patch(
            "app.lib.agent.builtin_tools.prediction_markets.get_markets",
            return_value=_env(None, error="all platforms down"),
        ):
            result = await handle_search_prediction_markets({"query": "x"}, ctx)
        assert result.error == "all platforms down"


class TestGetPredictionMarket:
    @pytest.mark.asyncio
    async def test_happy_path(self, ctx):
        with patch(
            "app.lib.agent.builtin_tools.prediction_markets.get_market",
            return_value=_env(_MARKET),
        ) as mock_get:
            result = await handle_get_prediction_market(
                {"platform": "polymarket", "market_id": "512329"}, ctx
            )
        assert result.error is None
        assert result.output["data"]["yes_mid"] == 0.65
        mock_get.assert_called_once_with("polymarket", "512329")

    @pytest.mark.asyncio
    async def test_error_path(self, ctx):
        with patch(
            "app.lib.agent.builtin_tools.prediction_markets.get_market",
            return_value=_env(None, error="not found"),
        ):
            result = await handle_get_prediction_market(
                {"platform": "kalshi", "market_id": "NOPE"}, ctx
            )
        assert result.error == "not found"

"""Long-history prices + FRED macro series for factor research (#313).

C187: testing the Chen-Roll-Ross confidence-risk factor needs decades of
monthly data; the agent had 6 months of daily closes and no macro series.
"""

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def duckdb_tmp(tmp_path, monkeypatch):
    from app.lib import market_cache

    monkeypatch.setattr(market_cache, "_NIRVANA_DIR", tmp_path)
    monkeypatch.setattr(market_cache, "_DB_PATH", tmp_path / "market_data.duckdb")
    saved = market_cache._connection
    market_cache._connection = None
    yield market_cache
    if market_cache._connection is not None:
        market_cache._connection.close()
    market_cache._connection = saved


def _ctx():
    from app.lib.agent.tool_protocol import ToolContext

    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


DAILY = [
    {"date": "2020-01-02", "close": 1.0},
    {"date": "2020-01-31", "close": 2.0},
    {"date": "2020-02-03", "close": 3.0},
    {"date": "2020-02-28", "close": 4.0},
    {"date": "2020-03-02", "close": 5.0},
]


# ── resampling ─────────────────────────────────────────────────────────────


def test_resample_monthly_keeps_last_close_of_each_month():
    from app.lib.market_data import _resample

    assert _resample(DAILY, "1mo") == [
        {"date": "2020-01-31", "close": 2.0},
        {"date": "2020-02-28", "close": 4.0},
        {"date": "2020-03-02", "close": 5.0},
    ]


def test_resample_daily_is_identity():
    from app.lib.market_data import _resample

    assert _resample(DAILY, "1d") == DAILY


# ── get_history ────────────────────────────────────────────────────────────


def test_get_history_long_monthly_goes_to_provider_and_resamples():
    from app.lib import market_data

    with (
        patch.object(
            market_data, "_walk_chain", return_value=(DAILY, "yfinance")
        ) as walk,
        patch.object(market_data.market_cache, "cache_history") as cache,
    ):
        env = market_data.get_history("lqd", months=240, interval="1mo")

    provider = MagicMock()
    walk.call_args.args[2](provider)
    provider.get_history.assert_called_once_with("LQD", 240, adjusted=False)
    assert [r["close"] for r in env["data"]] == [2.0, 4.0, 5.0]
    assert env["meta"]["source"] == "yfinance"
    cache.assert_called_once()  # daily unadjusted closes still cached


def test_get_history_adjusted_skips_daily_cache():
    """Adjusted closes must never land in daily_prices (unadjusted closes)."""
    from app.lib import market_data

    with (
        patch.object(
            market_data, "_walk_chain", return_value=(DAILY, "yfinance")
        ) as walk,
        patch.object(market_data.market_cache, "cache_history") as cache,
        patch.object(market_data.market_cache, "get_cached_history") as read,
    ):
        market_data.get_history("TLT", months=12, adjusted=True)

    provider = MagicMock()
    walk.call_args.args[2](provider)
    provider.get_history.assert_called_once_with("TLT", 12, adjusted=True)
    cache.assert_not_called()
    read.assert_not_called()


# ── FRED ───────────────────────────────────────────────────────────────────


def test_fred_series_without_key_is_a_clear_failure_envelope(monkeypatch):
    from app.lib import market_data

    monkeypatch.setattr(market_data, "_fred_api_key", lambda: "")
    env = market_data.get_fred_series("BAA")
    assert env["data"] is None
    assert env["meta"]["error_class"] == "MissingApiKey"
    assert "fred_api_key" in env["meta"]["error"]
    assert "Settings" in env["meta"]["error"]


def _fred_response(payload):
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_fred_series_parses_caches_and_is_sql_joinable(duckdb_tmp, monkeypatch):
    from app.lib import market_data

    monkeypatch.setattr(market_data, "_fred_api_key", lambda: "k")
    payload = {
        "observations": [
            {"date": "1990-01-01", "value": "9.5"},
            {"date": "1990-02-01", "value": "."},  # FRED missing value
            {"date": "1990-03-01", "value": "9.7"},
        ]
    }
    with patch.object(
        market_data.httpx, "get", return_value=_fred_response(payload)
    ) as get:
        env = market_data.get_fred_series("baa", start="1990-01-01", frequency="m")

    params = get.call_args.kwargs["params"]
    assert params["series_id"] == "BAA"
    assert params["observation_start"] == "1990-01-01"
    assert params["frequency"] == "m"
    assert env["data"]["series_id"] == "BAA"
    assert env["data"]["observations"] == [
        {"date": "1990-01-01", "value": 9.5},
        {"date": "1990-03-01", "value": 9.7},
    ]
    assert env["meta"]["source"] == "fred"

    rows = (
        duckdb_tmp._get_connection()
        .execute("SELECT series_id, value FROM fred_observations ORDER BY date")
        .fetchall()
    )
    assert rows == [("BAA", 9.5), ("BAA", 9.7)]


def test_fred_search_returns_series_metadata(monkeypatch):
    from app.lib import market_data

    monkeypatch.setattr(market_data, "_fred_api_key", lambda: "k")
    payload = {
        "seriess": [
            {
                "id": "BAA",
                "title": "Moody's Seasoned Baa Corporate Bond Yield",
                "frequency_short": "M",
                "units_short": "%",
                "observation_start": "1919-01-01",
                "observation_end": "2026-11-01",
                "popularity": 70,
            }
        ]
    }
    with patch.object(market_data.httpx, "get", return_value=_fred_response(payload)):
        env = market_data.search_fred("baa corporate yield")

    assert env["data"] == [
        {
            "id": "BAA",
            "title": "Moody's Seasoned Baa Corporate Bond Yield",
            "frequency": "M",
            "units": "%",
            "observation_start": "1919-01-01",
            "observation_end": "2026-11-01",
        }
    ]


# ── agent tools ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_stocks_history_passes_depth_params_through():
    from app.lib.agent import builtin_tools

    env = {"data": DAILY, "meta": {"symbol": "LQD", "source": "x"}}
    with patch.object(builtin_tools.market_data, "get_history", return_value=env) as gh:
        res = await builtin_tools.handle_get_price_history(
            {"symbol": "lqd", "months": 300, "interval": "1mo", "adjusted": True},
            _ctx(),
        )
    gh.assert_called_once_with("LQD", months=300, interval="1mo", adjusted=True)
    assert res.output["data"]["interval"] == "1mo"


@pytest.mark.asyncio
async def test_stocks_history_rejects_long_daily_series():
    from app.lib.agent import builtin_tools

    res = await builtin_tools.handle_get_price_history(
        {"symbol": "SPY", "months": 120}, _ctx()
    )
    assert res.error and "1mo" in res.error


def test_macro_tool_registered_with_series_and_search():
    from app.lib.agent.builtin_tools import build_builtin_registry

    tool = build_builtin_registry().get("macro")
    assert tool is not None
    assert tool.input_schema["properties"]["operation"]["enum"] == [
        "search",
        "series",
    ]


@pytest.mark.asyncio
async def test_macro_series_missing_key_surfaces_error():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib import market_data

    tool = build_builtin_registry().get("macro")
    with patch.object(market_data, "_fred_api_key", return_value=""):
        res = await tool.handler({"operation": "series", "series_id": "BAA"}, _ctx())
    assert res.error and "fred_api_key" in res.error

"""prediction_markets orchestrator — envelopes, caching, prefixed symbols."""

from __future__ import annotations

from unittest.mock import MagicMock

import duckdb
import pytest

from app.lib.providers.base import ProviderError, SymbolNotFoundError


_MARKET = {
    "platform": "polymarket",
    "market_id": "512329",
    "ticker": None,
    "event_ticker": "fed-september",
    "question": "Will the Fed cut rates in September?",
    "category": "Economics",
    "status": "active",
    "yes_bid": 0.64,
    "yes_ask": 0.66,
    "no_bid": 0.34,
    "no_ask": 0.36,
    "yes_mid": 0.65,
    "no_mid": 0.35,
    "yes_spread": 0.02,
    "last_price": 0.65,
    "outcome_prices": [0.65, 0.35],
    "volume": 123456.78,
    "volume_24h": 2345.6,
    "liquidity": 50000.0,
    "open_interest": None,
    "close_time": "2026-09-30T00:00:00+00:00",
    "days_until_close": 85.0,
    "url": "https://polymarket.com/market/fed-cut-september",
}


@pytest.fixture(autouse=True)
def mem_cache(monkeypatch):
    """In-memory DuckDB so tests never touch ~/.nirvana/market_data.duckdb."""
    conn = duckdb.connect(":memory:")
    monkeypatch.setattr("app.lib.market_cache._connection", conn)
    from app.lib import market_cache

    market_cache._init_tables(conn)
    yield conn


@pytest.fixture
def stub_provider(monkeypatch):
    provider = MagicMock()
    provider.get_markets.return_value = [_MARKET]
    provider.get_market.return_value = _MARKET
    from app.lib import prediction_markets

    monkeypatch.setattr(prediction_markets, "_get_provider", lambda platform: provider)
    return provider


class TestGetMarket:
    def test_envelope_shape(self, stub_provider):
        from app.lib import prediction_markets

        env = prediction_markets.get_market("polymarket", "512329")
        assert env["data"]["question"] == _MARKET["question"]
        assert env["meta"]["symbol"] == "polymarket:512329"
        assert env["meta"]["source"] == "polymarket"
        assert env["meta"]["is_stale"] is False

    def test_second_call_hits_cache(self, stub_provider):
        from app.lib import prediction_markets

        prediction_markets.get_market("polymarket", "512329")
        env = prediction_markets.get_market("polymarket", "512329")
        assert env["meta"]["source"] == "cache"
        assert stub_provider.get_market.call_count == 1

    def test_provider_failure_returns_failure_envelope(self, monkeypatch):
        from app.lib import prediction_markets

        provider = MagicMock()
        provider.get_market.side_effect = SymbolNotFoundError("no such market")
        monkeypatch.setattr(prediction_markets, "_get_provider", lambda p: provider)
        env = prediction_markets.get_market("polymarket", "nope")
        assert env["data"] is None
        assert env["meta"]["error_class"] == "SymbolNotFoundError"
        assert env["meta"]["is_stale"] is True

    def test_unknown_platform_is_failure_envelope(self):
        from app.lib import prediction_markets

        env = prediction_markets.get_market("predictit", "x")
        assert env["data"] is None
        assert "platform" in env["meta"]["error"]


class TestGetMarkets:
    def test_single_platform(self, stub_provider):
        from app.lib import prediction_markets

        env = prediction_markets.get_markets(platform="polymarket", limit=5)
        assert len(env["data"]) == 1
        assert env["meta"]["source"] == "polymarket"

    def test_both_platforms_merged(self, monkeypatch):
        from app.lib import prediction_markets

        poly = MagicMock()
        poly.get_markets.return_value = [_MARKET]
        kalshi = MagicMock()
        kalshi.get_markets.return_value = [
            {**_MARKET, "platform": "kalshi", "market_id": "KX-1"}
        ]
        providers = {"polymarket": poly, "kalshi": kalshi}
        monkeypatch.setattr(prediction_markets, "_get_provider", providers.__getitem__)
        env = prediction_markets.get_markets(limit=10)
        platforms = {m["platform"] for m in env["data"]}
        assert platforms == {"polymarket", "kalshi"}

    def test_one_platform_failing_still_returns_other(self, monkeypatch):
        from app.lib import prediction_markets

        poly = MagicMock()
        poly.get_markets.return_value = [_MARKET]
        kalshi = MagicMock()
        kalshi.get_markets.side_effect = ProviderError(
            "Kalshi credentials not configured"
        )
        providers = {"polymarket": poly, "kalshi": kalshi}
        monkeypatch.setattr(prediction_markets, "_get_provider", providers.__getitem__)
        env = prediction_markets.get_markets(limit=10)
        assert len(env["data"]) == 1
        assert "kalshi" in env["meta"]["error"].lower()

    def test_all_platforms_failing_is_failure_envelope(self, monkeypatch):
        from app.lib import prediction_markets

        provider = MagicMock()
        provider.get_markets.side_effect = ProviderError("down")
        monkeypatch.setattr(prediction_markets, "_get_provider", lambda p: provider)
        env = prediction_markets.get_markets(limit=10)
        assert env["data"] is None
        assert env["meta"]["error"]


class TestGetMarketPrice:
    def test_pm_prefix_dispatch(self, stub_provider):
        from app.lib import prediction_markets

        env = prediction_markets.get_market_price("PM:512329")
        assert env["data"]["price"] == pytest.approx(0.65)
        stub_provider.get_market.assert_called_once_with("512329")

    def test_kx_prefix_dispatch(self, monkeypatch):
        from app.lib import prediction_markets

        provider = MagicMock()
        provider.get_market.return_value = {
            **_MARKET,
            "platform": "kalshi",
            "market_id": "KXHIGHNY-26JUL07-B85.5",
        }
        monkeypatch.setattr(prediction_markets, "_get_provider", lambda p: provider)
        env = prediction_markets.get_market_price("KX:KXHIGHNY-26JUL07-B85.5")
        assert env["data"]["price"] == pytest.approx(0.65)
        # case-sensitive id passed through untouched
        provider.get_market.assert_called_once_with("KXHIGHNY-26JUL07-B85.5")

    def test_bad_prefix_is_failure_envelope(self):
        from app.lib import prediction_markets

        env = prediction_markets.get_market_price("AAPL")
        assert env["data"] is None
        assert env["meta"]["error"]


class TestCacheAccessors:
    def test_prediction_market_roundtrip(self):
        from app.lib import market_cache

        market_cache.cache_prediction_market("polymarket", "512329", _MARKET)
        got = market_cache.get_cached_prediction_market("polymarket", "512329")
        assert got["question"] == _MARKET["question"]

    def test_miss_returns_none(self):
        from app.lib import market_cache

        assert market_cache.get_cached_prediction_market("kalshi", "missing") is None

    def test_snapshot_append(self, mem_cache):
        from app.lib import market_cache

        market_cache.append_prediction_snapshot(_MARKET)
        rows = mem_cache.execute(
            "SELECT platform, market_id, yes_bid FROM prediction_market_snapshots"
        ).fetchall()
        assert rows == [("polymarket", "512329", 0.64)]


class TestConfig:
    def test_kalshi_keys_in_default_config(self):
        from app.lib.config_manager import DEFAULT_CONFIG, SECRET_KEYS

        assert "kalshi_api_key_id" in DEFAULT_CONFIG
        assert "kalshi_private_key_pem" in DEFAULT_CONFIG
        assert "kalshi_private_key_pem" in SECRET_KEYS

    def test_settings_properties(self, monkeypatch):
        from app.config import settings

        monkeypatch.setenv("KALSHI_API_KEY_ID", "abc")
        assert settings.KALSHI_API_KEY_ID == "abc"

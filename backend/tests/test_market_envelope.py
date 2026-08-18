"""Tests for MarketEnvelope data contract (F-C2 / IP6)."""

import pytest
from datetime import datetime, timezone, timedelta

from app.lib.agent.market_envelope import MarketMeta, wrap_market_result


class TestMarketMeta:
    def test_fresh_data_not_stale(self):
        meta = MarketMeta(
            symbol="AAPL",
            as_of=datetime.now(timezone.utc),
            source="fmp",
            ttl_seconds=900,
            is_stale=False,
        )
        assert not meta.is_stale
        assert meta.symbol == "AAPL"
        assert meta.ttl_seconds == 900

    def test_stale_flag(self):
        meta = MarketMeta(
            symbol="AAPL",
            as_of=datetime.now(timezone.utc) - timedelta(hours=1),
            source="fmp",
            ttl_seconds=900,
            is_stale=True,
        )
        assert meta.is_stale


class TestWrapMarketResult:
    def test_wrap_fresh_data(self):
        now = datetime.now(timezone.utc)
        envelope = wrap_market_result(
            data={"price": 150.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=900,
            fetched_at=now,
        )
        assert envelope["data"] == {"price": 150.0}
        assert envelope["meta"]["symbol"] == "AAPL"
        assert envelope["meta"]["source"] == "fmp"
        assert envelope["meta"]["ttl_seconds"] == 900
        assert envelope["meta"]["is_stale"] is False

    def test_wrap_stale_data(self):
        old = datetime.now(timezone.utc) - timedelta(minutes=20)
        envelope = wrap_market_result(
            data={"price": 150.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=900,  # 15 min
            fetched_at=old,
        )
        assert envelope["meta"]["is_stale"] is True

    def test_wrap_without_fetched_at_defaults_to_fresh(self):
        envelope = wrap_market_result(
            data={"price": 150.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=900,
        )
        assert envelope["meta"]["is_stale"] is False

    def test_wrap_list_data(self):
        data = [{"date": "2026-01-01", "close": 150.0}]
        envelope = wrap_market_result(
            data=data,
            symbol="AAPL",
            source="fmp",
            ttl_seconds=86400,
        )
        assert envelope["data"] == data
        assert envelope["meta"]["ttl_seconds"] == 86400

    def test_meta_as_of_is_iso_string(self):
        envelope = wrap_market_result(
            data={},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=900,
            fetched_at=datetime(2026, 4, 18, 12, 0, 0, tzinfo=timezone.utc),
        )
        assert envelope["meta"]["as_of"] == "2026-04-18T12:00:00+00:00"


class TestExpiresAt:
    def test_null_expires_at_falls_back_to_ttl_fresh(self):
        # No expires_at -> behaves exactly as today (ttl-based).
        envelope = wrap_market_result(
            data={"eps": 6.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=86400,
        )
        assert envelope["meta"]["is_stale"] is False
        assert envelope["meta"]["expires_at"] is None

    def test_null_expires_at_falls_back_to_ttl_stale(self):
        old = datetime.now(timezone.utc) - timedelta(minutes=20)
        envelope = wrap_market_result(
            data={"eps": 6.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=900,
            fetched_at=old,
        )
        assert envelope["meta"]["is_stale"] is True

    def test_expires_at_future_not_stale_ignores_ttl(self):
        # Data is old vs ttl but expires_at is in the future -> fresh.
        old = datetime.now(timezone.utc) - timedelta(days=2)
        future = datetime.now(timezone.utc) + timedelta(days=30)
        envelope = wrap_market_result(
            data={"eps": 6.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=86400,  # would be stale by ttl
            fetched_at=old,
            expires_at=future,
        )
        assert envelope["meta"]["is_stale"] is False
        assert envelope["meta"]["expires_at"] == future.isoformat()

    def test_expires_at_past_is_stale_within_ttl(self):
        # Fresh vs ttl (just fetched) but past next-filing date -> stale.
        past = datetime.now(timezone.utc) - timedelta(days=1)
        envelope = wrap_market_result(
            data={"eps": 6.0},
            symbol="AAPL",
            source="fmp",
            ttl_seconds=86400,  # would be fresh by ttl
            expires_at=past,
        )
        assert envelope["meta"]["is_stale"] is True

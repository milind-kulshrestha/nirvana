"""Tests for cache metadata helpers (fetched_at timestamps)."""
import json
import pytest
import duckdb
from datetime import datetime, timezone, timedelta


@pytest.fixture
def mock_conn(monkeypatch):
    conn = duckdb.connect(":memory:")
    monkeypatch.setattr("app.lib.market_cache._connection", conn)
    from app.lib import market_cache
    market_cache._init_tables(conn)
    return conn


class TestGetQuoteFetchedAt:
    def test_returns_timestamp_for_cached_quote(self, mock_conn):
        from app.lib.market_cache import cache_quote, get_quote_fetched_at
        cache_quote("TEST_META", {"price": 100})
        result = get_quote_fetched_at("TEST_META")
        assert result is not None
        assert isinstance(result, datetime)
        assert result.tzinfo is not None  # must be timezone-aware

    def test_returns_none_for_missing_quote(self, mock_conn):
        from app.lib.market_cache import get_quote_fetched_at
        result = get_quote_fetched_at("NONEXISTENT_XYZ_999")
        assert result is None

    def test_returns_timestamp_regardless_of_ttl(self, mock_conn):
        """fetched_at should be returned even if the quote is expired."""
        from app.lib.market_cache import get_quote_fetched_at
        # Insert a quote with a very old timestamp (well past TTL)
        old_time = datetime(2020, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        mock_conn.execute(
            "INSERT OR REPLACE INTO quotes_cache (symbol, data, fetched_at) VALUES (?, ?::JSON, ?)",
            ["OLD_META_TEST", json.dumps({"price": 50}), old_time],
        )
        result = get_quote_fetched_at("OLD_META_TEST")
        assert result is not None
        # Should be the old timestamp, not filtered by TTL
        age = (datetime.now(timezone.utc) - result).total_seconds()
        assert age > 86400  # definitely more than a day old


class TestGetFundamentalsFetchedAt:
    def test_returns_timestamp_for_cached_fundamentals(self, mock_conn):
        from app.lib.market_cache import cache_fundamentals, get_fundamentals_fetched_at
        cache_fundamentals("TEST_FUND_META", {"pe_ratio": 25})
        result = get_fundamentals_fetched_at("TEST_FUND_META")
        assert result is not None
        assert isinstance(result, datetime)

    def test_returns_none_for_missing_fundamentals(self, mock_conn):
        from app.lib.market_cache import get_fundamentals_fetched_at
        result = get_fundamentals_fetched_at("NONEXISTENT_FUND_999")
        assert result is None

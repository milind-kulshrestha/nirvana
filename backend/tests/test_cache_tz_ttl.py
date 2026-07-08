"""Regression tests for issue #144.

TTL'd cache writers stored tz-aware UTC datetimes. DuckDB's TIMESTAMP is
timezone-naive, so the client converts the aware value to the *session-local*
timezone before storing; readers then reinterpret the naive value as UTC. On
any machine whose session TZ is behind UTC, a freshly-written row's stamp reads
back hours old and TTL reads miss.

Each test pins the DuckDB session TimeZone to a non-UTC zone so the skew is
reproduced deterministically regardless of the host's local timezone (a UTC CI
box would otherwise hide the bug). Assertions check the *stored stamp* is
~now — the root-cause contract every TTL read depends on — rather than a plain
roundtrip, since the 24h fundamentals/holdings TTLs would mask a 4h skew.
"""

from datetime import datetime, timezone

import duckdb
import pytest


@pytest.fixture
def skewed_conn(monkeypatch):
    """In-memory DuckDB whose session TZ is behind UTC (emulates US-East)."""
    conn = duckdb.connect(":memory:")
    conn.execute("SET TimeZone='America/New_York'")
    monkeypatch.setattr("app.lib.market_cache._connection", conn)
    from app.lib import market_cache

    market_cache._init_tables(conn)
    return conn


def _stored_age_seconds(conn, table: str, symbol: str) -> float:
    """Age of the persisted fetched_at, read back the way TTL readers do."""
    stored = conn.execute(
        f"SELECT fetched_at FROM {table} WHERE symbol = ?", [symbol]
    ).fetchone()[0]
    return abs(
        (
            datetime.now(timezone.utc) - stored.replace(tzinfo=timezone.utc)
        ).total_seconds()
    )


def test_quote_stamp_is_now_under_nonutc_tz(skewed_conn):
    from app.lib.market_cache import cache_quote, get_cached_quote

    cache_quote("TZ_QUOTE", {"price": 1.0})
    assert _stored_age_seconds(skewed_conn, "quotes_cache", "TZ_QUOTE") < 60
    assert get_cached_quote("TZ_QUOTE") == {"price": 1.0}


def test_fundamentals_stamp_is_now_under_nonutc_tz(skewed_conn):
    from app.lib.market_cache import cache_fundamentals, get_cached_fundamentals

    cache_fundamentals("TZ_FUND", {"pe_ratio": 25})
    assert _stored_age_seconds(skewed_conn, "fundamentals", "TZ_FUND") < 60
    assert get_cached_fundamentals("TZ_FUND") == {"pe_ratio": 25}


def test_etf_holdings_stamp_is_now_under_nonutc_tz(skewed_conn):
    from app.lib.market_cache import save_etf_holdings, get_etf_holdings

    holdings = [{"symbol": "AAPL", "weight": 0.07}]
    save_etf_holdings("TZ_ETF", holdings)
    assert _stored_age_seconds(skewed_conn, "etf_holdings", "TZ_ETF") < 60
    assert get_etf_holdings("TZ_ETF") == holdings

"""Typed stock_metrics table: materialize #190 envelopes for rank + screen (#191).

#190's per-symbol metrics live as JSON blobs in quotes_cache — you can't
ORDER BY / WHERE across the watchlist universe. This table flattens the
get_performance + get_technicals envelopes into one typed row per (symbol, date)
so the agent can rank ("top 5 by 1w return") and screen ("RSI>70 and down on the
week") cross-sectionally via the existing SELECT-only query_market_data tool.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import duckdb
import pytest


@pytest.fixture
def mock_conn(monkeypatch):
    conn = duckdb.connect(":memory:")
    monkeypatch.setattr("app.lib.market_cache._connection", conn)
    from app.lib import market_cache

    market_cache._init_tables(conn)
    return conn


# Full envelope-data shapes: get_performance (7 returns) + get_technicals (5).
PERF = {
    "one_day_return": 0.01,
    "one_week_return": 0.05,
    "one_month_return": 0.10,
    "three_month_return": 0.20,
    "six_month_return": 0.30,
    "ytd_return": 0.15,
    "one_year_return": 0.40,
}
TECH = {
    "vol_30d": 0.25,
    "rsi_14": 72.0,
    "atr_pct": 2.1,
    "dist_ma200": 12.0,
    "high_52w_pct": -3.0,
}
_DATE = date(2026, 7, 24)


def _upsert(sym, perf=None, tech=None, d=_DATE):
    from app.lib import market_cache

    built = datetime.now(timezone.utc).replace(tzinfo=None)
    market_cache.upsert_stock_metrics(
        sym,
        d,
        {**PERF, **(perf or {})},
        {**TECH, **(tech or {})},
        built,
    )


# --- flatten: envelope keys map 1:1 to columns -----------------------------


def test_flatten_maps_envelope_keys_to_columns(mock_conn):
    _upsert("AAPL")

    row = (
        mock_conn.execute("SELECT * FROM stock_metrics WHERE symbol = 'AAPL'")
        .fetchdf()
        .iloc[0]
    )

    for key, val in {**PERF, **TECH}.items():
        assert row[key] == pytest.approx(val), key
    assert row["symbol"] == "AAPL"
    assert str(row["date"])[:10] == "2026-07-24"


def test_flatten_tolerates_missing_keys(mock_conn):
    # A thin envelope (rsi_14 only) leaves the other technicals columns NULL.
    from app.lib import market_cache

    built = datetime.now(timezone.utc).replace(tzinfo=None)
    market_cache.upsert_stock_metrics(
        "THIN", _DATE, {"one_week_return": 0.02}, {"rsi_14": 40.0}, built
    )

    row = mock_conn.execute(
        "SELECT one_week_return, rsi_14, vol_30d, one_year_return "
        "FROM stock_metrics WHERE symbol = 'THIN'"
    ).fetchone()
    assert row[0] == pytest.approx(0.02)
    assert row[1] == pytest.approx(40.0)
    assert row[2] is None  # vol_30d absent -> NULL
    assert row[3] is None  # one_year_return absent -> NULL


# --- rank + screen via SELECT-only query -----------------------------------


def test_rank_top_by_one_week_return(mock_conn):
    _upsert("AAA", perf={"one_week_return": 0.08})
    _upsert("BBB", perf={"one_week_return": 0.03})
    _upsert("CCC", perf={"one_week_return": 0.12})

    rows = mock_conn.execute(
        """
        SELECT symbol, one_week_return FROM stock_metrics
        WHERE date = (SELECT max(date) FROM stock_metrics)
        ORDER BY one_week_return DESC LIMIT 2
        """
    ).fetchall()
    assert [r[0] for r in rows] == ["CCC", "AAA"]


def test_screen_overbought_and_down_on_week(mock_conn):
    _upsert("HOT", perf={"one_week_return": -0.02}, tech={"rsi_14": 75.0})  # match
    _upsert("HIGH", perf={"one_week_return": 0.05}, tech={"rsi_14": 80.0})  # up: no
    _upsert("COOL", perf={"one_week_return": -0.04}, tech={"rsi_14": 45.0})  # calm: no

    rows = mock_conn.execute(
        """
        SELECT symbol FROM stock_metrics
        WHERE date = (SELECT max(date) FROM stock_metrics)
          AND rsi_14 > 70 AND one_week_return < 0
        """
    ).fetchall()
    assert {r[0] for r in rows} == {"HOT"}


# --- idempotency + schema evolution ----------------------------------------


def test_same_day_reupsert_replaces_row(mock_conn):
    _upsert("AAPL", perf={"one_week_return": 0.05})
    _upsert("AAPL", perf={"one_week_return": 0.09})  # same (symbol, date)

    rows = mock_conn.execute(
        "SELECT one_week_return FROM stock_metrics WHERE symbol = 'AAPL'"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == pytest.approx(0.09)


def test_additive_alter_leaves_rows_readable(mock_conn):
    _upsert("AAPL")
    mock_conn.execute("ALTER TABLE stock_metrics ADD COLUMN beta DOUBLE")

    row = mock_conn.execute(
        "SELECT one_week_return, beta FROM stock_metrics WHERE symbol = 'AAPL'"
    ).fetchone()
    assert row[0] == pytest.approx(PERF["one_week_return"])
    assert row[1] is None  # new column reads NULL on pre-existing rows


# --- daily_snapshot materialization ----------------------------------------


def _env(data):
    return {"data": data, "meta": {"source": "yfinance", "is_stale": False}}


def test_daily_snapshot_materializes_stock_metrics(mock_conn, monkeypatch):
    from app.lib import scheduler, market_data

    monkeypatch.setattr(
        scheduler, "_get_all_watchlist_symbols", lambda: ["AAPL", "MSFT"]
    )
    monkeypatch.setattr(market_data, "get_history", lambda s, **k: _env([{"close": 1}]))
    monkeypatch.setattr(market_data, "get_performance", lambda s: _env(dict(PERF)))
    monkeypatch.setattr(market_data, "get_technicals", lambda s: _env(dict(TECH)))

    scheduler.daily_snapshot()

    rows = mock_conn.execute(
        "SELECT symbol, one_week_return, rsi_14 FROM stock_metrics ORDER BY symbol"
    ).fetchall()
    assert [r[0] for r in rows] == ["AAPL", "MSFT"]
    assert rows[0][1] == pytest.approx(PERF["one_week_return"])
    assert rows[0][2] == pytest.approx(TECH["rsi_14"])


def test_daily_snapshot_skips_symbol_on_provider_failure(mock_conn, monkeypatch):
    from app.lib import scheduler, market_data

    monkeypatch.setattr(
        scheduler, "_get_all_watchlist_symbols", lambda: ["GOOD", "BAD"]
    )
    monkeypatch.setattr(market_data, "get_history", lambda s, **k: _env([{"close": 1}]))
    monkeypatch.setattr(market_data, "get_technicals", lambda s: _env(dict(TECH)))

    def _perf(sym):
        if sym == "BAD":
            raise RuntimeError("provider down")
        return _env(dict(PERF))

    monkeypatch.setattr(market_data, "get_performance", _perf)

    scheduler.daily_snapshot()

    rows = mock_conn.execute("SELECT symbol FROM stock_metrics").fetchall()
    assert {r[0] for r in rows} == {"GOOD"}  # BAD skipped, job continued

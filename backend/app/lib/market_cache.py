"""
DuckDB-based market data cache layer.

Stores time-series price data, quote snapshots, and fundamentals
separately from the main SQLite app-state database. DuckDB is
optimized for analytical / columnar workloads on market data.

Database location: ~/.nirvana/market_data.duckdb
"""

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb

# ---------------------------------------------------------------------------
# Connection management
# ---------------------------------------------------------------------------

_NIRVANA_DIR = Path.home() / ".nirvana"
_DB_PATH = _NIRVANA_DIR / "market_data.duckdb"

_lock = threading.Lock()
_connection: duckdb.DuckDBPyConnection | None = None


def _get_connection() -> duckdb.DuckDBPyConnection:
    """Return a lazily-initialised DuckDB connection (singleton)."""
    global _connection
    if _connection is not None:
        return _connection

    with _lock:
        # Double-check after acquiring the lock
        if _connection is not None:
            return _connection

        _NIRVANA_DIR.mkdir(parents=True, exist_ok=True)
        _connection = duckdb.connect(str(_DB_PATH))
        _init_tables(_connection)
        return _connection


def _init_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Create cache tables if they don't already exist."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_prices (
            symbol  VARCHAR NOT NULL,
            date    DATE    NOT NULL,
            open    DOUBLE,
            high    DOUBLE,
            low     DOUBLE,
            close   DOUBLE,
            volume  BIGINT,
            PRIMARY KEY (symbol, date)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS fred_observations (
            series_id VARCHAR NOT NULL,
            date      DATE    NOT NULL,
            value     DOUBLE,
            PRIMARY KEY (series_id, date)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS quotes_cache (
            symbol      VARCHAR PRIMARY KEY,
            data        JSON NOT NULL,
            fetched_at  TIMESTAMP NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS fundamentals (
            symbol      VARCHAR PRIMARY KEY,
            data        JSON NOT NULL,
            fetched_at  TIMESTAMP NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS etf_snapshot (
            symbol          VARCHAR NOT NULL,
            name            VARCHAR,
            group_name      VARCHAR NOT NULL,
            built_at        TIMESTAMP NOT NULL,
            daily           DOUBLE,
            intra           DOUBLE,
            d5              DOUBLE,
            d20             DOUBLE,
            atr_pct         DOUBLE,
            dist_sma50_atr  DOUBLE,
            rs              DOUBLE,
            abc             VARCHAR,
            long_etfs       VARCHAR,
            short_etfs      VARCHAR,
            rrs_chart       VARCHAR
        )
    """)

    # Add name column if it doesn't exist (for existing tables)
    try:
        conn.execute("ALTER TABLE etf_snapshot ADD COLUMN name VARCHAR")
    except Exception:
        pass  # Column already exists

    conn.execute("""
        CREATE TABLE IF NOT EXISTS etf_holdings (
            symbol      VARCHAR PRIMARY KEY,
            data        VARCHAR NOT NULL,
            fetched_at  TIMESTAMP NOT NULL
        )
    """)

    # Typed per-symbol metrics, one row per (symbol, date) — flattens the
    # get_performance + get_technicals envelopes so the agent can rank/screen
    # cross-sectionally via query_market_data (#191). Materialized by the
    # daily_snapshot scheduler job; schema evolves via additive ALTER (below).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stock_metrics (
            symbol             VARCHAR   NOT NULL,
            date               DATE      NOT NULL,
            one_day_return     DOUBLE,
            one_week_return    DOUBLE,
            one_month_return   DOUBLE,
            three_month_return DOUBLE,
            six_month_return   DOUBLE,
            ytd_return         DOUBLE,
            one_year_return    DOUBLE,
            vol_30d            DOUBLE,
            rsi_14             DOUBLE,
            atr_pct            DOUBLE,
            dist_ma200         DOUBLE,
            high_52w_pct       DOUBLE,
            built_at           TIMESTAMP NOT NULL,
            PRIMARY KEY (symbol, date)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS prediction_markets_cache (
            platform    VARCHAR NOT NULL,
            market_id   VARCHAR NOT NULL,
            data        JSON NOT NULL,
            fetched_at  TIMESTAMP NOT NULL,
            PRIMARY KEY (platform, market_id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS prediction_market_snapshots (
            platform    VARCHAR NOT NULL,
            market_id   VARCHAR NOT NULL,
            ts          TIMESTAMP NOT NULL,
            question    VARCHAR,
            yes_bid     DOUBLE,
            yes_ask     DOUBLE,
            no_bid      DOUBLE,
            no_ask      DOUBLE,
            last_price  DOUBLE,
            volume      DOUBLE,
            liquidity   DOUBLE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS arbitrage_opportunities (
            scan_id                VARCHAR NOT NULL,
            detected_at            TIMESTAMP NOT NULL,
            buy_platform           VARCHAR NOT NULL,
            sell_platform          VARCHAR NOT NULL,
            buy_market_id          VARCHAR NOT NULL,
            sell_market_id         VARCHAR NOT NULL,
            buy_question           VARCHAR,
            sell_question          VARCHAR,
            buy_price              DOUBLE,
            sell_price             DOUBLE,
            profit_pct             DOUBLE,
            max_size_usd           DOUBLE,
            liquidity_score        DOUBLE,
            spread_quality         DOUBLE,
            match_similarity       DOUBLE,
            annualized_return_pct  DOUBLE,
            risk_adjusted_score    DOUBLE,
            is_actionable          BOOLEAN
        )
    """)

    # ----- v2 schema: add `source` column to provider-backed tables. ----------
    # `source` carries provider provenance (e.g. 'yfinance', 'sec_edgar').
    # v1 chains are 1-deep so the column is informational; future multi-provider
    # chains may use it for cache invalidation per provider.
    for table in ("daily_prices", "quotes_cache", "fundamentals"):
        try:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN source VARCHAR DEFAULT 'yfinance'"
            )
        except Exception:
            pass  # Column already exists

    # ----- One-time cache reset on schema migration. --------------------------
    # When upgrading from the FMP/OpenBB era, drop existing rows: providers
    # changed (FMP → yfinance) and stale data could mislead the agent.
    # Idempotent: cache_meta tracks whether we've already reset.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cache_meta (
            key    VARCHAR PRIMARY KEY,
            value  VARCHAR NOT NULL
        )
    """)
    row = conn.execute(
        "SELECT value FROM cache_meta WHERE key = ?",
        ["schema_version"],
    ).fetchone()
    current_version = int(row[0]) if row else 0
    if current_version < 2:
        conn.execute("DELETE FROM daily_prices")
        conn.execute("DELETE FROM quotes_cache")
        conn.execute("DELETE FROM fundamentals")
        conn.execute(
            "INSERT OR REPLACE INTO cache_meta (key, value) VALUES (?, ?)",
            ["schema_version", "2"],
        )


# ---------------------------------------------------------------------------
# Quotes cache  (fresh if < 15 minutes old)
# ---------------------------------------------------------------------------

_QUOTE_TTL = timedelta(minutes=15)


def get_cached_quote(symbol: str) -> dict[str, Any] | None:
    """Return cached quote data if it was fetched less than 15 min ago."""
    conn = _get_connection()
    result = conn.execute(
        "SELECT data, fetched_at FROM quotes_cache WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()

    if result is None:
        return None

    data_json, fetched_at = result
    if (
        datetime.now(timezone.utc) - fetched_at.replace(tzinfo=timezone.utc)
        > _QUOTE_TTL
    ):
        return None

    return json.loads(data_json) if isinstance(data_json, str) else data_json


def get_cached_quote_with_ttl(
    symbol: str, ttl_minutes: int = 15
) -> dict[str, Any] | None:
    """Return cached quote data if it was fetched less than ttl_minutes ago."""
    conn = _get_connection()
    result = conn.execute(
        "SELECT data, fetched_at FROM quotes_cache WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()

    if result is None:
        return None

    data_json, fetched_at = result
    if datetime.now(timezone.utc) - fetched_at.replace(tzinfo=timezone.utc) > timedelta(
        minutes=ttl_minutes
    ):
        return None

    return json.loads(data_json) if isinstance(data_json, str) else data_json


def cache_quote(symbol: str, data: dict[str, Any]) -> None:
    """Upsert a quote into the cache."""
    conn = _get_connection()
    # Store naive UTC: DuckDB TIMESTAMP is tz-naive, so an aware value gets
    # skewed to session-local time and readers reinterpret it as UTC (#144).
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    conn.execute(
        """
        INSERT OR REPLACE INTO quotes_cache (symbol, data, fetched_at)
        VALUES (?, ?::JSON, ?)
        """,
        [symbol.upper(), json.dumps(data), now],
    )


def get_quote_fetched_at(symbol: str) -> datetime | None:
    """Return the fetched_at timestamp for a cached quote, ignoring TTL.

    Used by the MarketEnvelope to compute data freshness.
    Returns a timezone-aware UTC datetime, or None if not cached.
    """
    conn = _get_connection()
    result = conn.execute(
        "SELECT fetched_at FROM quotes_cache WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()
    if result is None:
        return None
    return result[0].replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Daily price history cache
# ---------------------------------------------------------------------------


def get_cached_history(
    symbol: str,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]] | None:
    """
    Return cached daily prices for *symbol* between *start_date* and
    *end_date* (inclusive, ISO-8601 date strings).

    Returns a list of dicts or ``None`` if there are no cached rows for
    the requested range.
    """
    conn = _get_connection()
    rows = conn.execute(
        """
        SELECT symbol, date, open, high, low, close, volume
        FROM daily_prices
        WHERE symbol = ? AND date BETWEEN ?::DATE AND ?::DATE
        ORDER BY date
        """,
        [symbol.upper(), start_date, end_date],
    ).fetchall()

    if not rows:
        return None

    columns = ["symbol", "date", "open", "high", "low", "close", "volume"]
    return [
        {
            col: (val.isoformat() if col == "date" else val)
            for col, val in zip(columns, row)
        }
        for row in rows
    ]


def cache_history(symbol: str, records: list[dict[str, Any]]) -> None:
    """
    Upsert daily price records for *symbol*.

    Each dict in *records* must contain at least: date, open, high, low,
    close, volume.
    """
    conn = _get_connection()
    sym = symbol.upper()
    for rec in records:
        conn.execute(
            """
            INSERT OR REPLACE INTO daily_prices
                (symbol, date, open, high, low, close, volume)
            VALUES (?, ?::DATE, ?, ?, ?, ?, ?)
            """,
            [
                sym,
                rec["date"],
                rec.get("open"),
                rec.get("high"),
                rec.get("low"),
                rec.get("close"),
                rec.get("volume"),
            ],
        )


def cache_fred_observations(series_id: str, observations: list[dict[str, Any]]) -> None:
    """Upsert FRED observations ``[{date, value}]`` for *series_id* (#313)."""
    conn = _get_connection()
    conn.executemany(
        "INSERT OR REPLACE INTO fred_observations (series_id, date, value) "
        "VALUES (?, ?::DATE, ?)",
        [[series_id.upper(), o["date"], o["value"]] for o in observations],
    )


# ---------------------------------------------------------------------------
# Typed stock_metrics table  (#191) — one row per (symbol, date) so the agent
# can rank + screen across the watchlist via the SELECT-only query_market_data.
# ---------------------------------------------------------------------------

# Envelope keys flattened 1:1 into columns. Additive-only: append here (and via
# ALTER TABLE ... ADD COLUMN) when get_performance/get_technicals grow a field.
_STOCK_METRICS_PERF_COLS = (
    "one_day_return",
    "one_week_return",
    "one_month_return",
    "three_month_return",
    "six_month_return",
    "ytd_return",
    "one_year_return",
)
_STOCK_METRICS_TECH_COLS = (
    "vol_30d",
    "rsi_14",
    "atr_pct",
    "dist_ma200",
    "high_52w_pct",
)


def upsert_stock_metrics(
    symbol: str,
    date,
    performance: dict[str, Any],
    technicals: dict[str, Any],
    built_at: datetime,
) -> None:
    """Flatten the get_performance + get_technicals envelope data into one typed
    (symbol, date) row via INSERT OR REPLACE — same-day re-runs replace, history
    accumulates. Missing envelope keys write NULL (thin/partial data tolerated).
    """
    conn = _get_connection()
    metric_cols = _STOCK_METRICS_PERF_COLS + _STOCK_METRICS_TECH_COLS
    cols = ["symbol", "date", *metric_cols, "built_at"]
    values = [
        symbol.upper(),
        date,
        *(performance.get(c) for c in _STOCK_METRICS_PERF_COLS),
        *(technicals.get(c) for c in _STOCK_METRICS_TECH_COLS),
        built_at,
    ]
    placeholders = ["?", "?::DATE", *(["?"] * len(metric_cols)), "?"]
    conn.execute(
        f"INSERT OR REPLACE INTO stock_metrics ({', '.join(cols)}) "  # cols are constants
        f"VALUES ({', '.join(placeholders)})",
        values,
    )


# ---------------------------------------------------------------------------
# Fundamentals cache  (fresh if < 24 hours old)
# ---------------------------------------------------------------------------

_FUNDAMENTALS_TTL = timedelta(hours=24)


def get_cached_fundamentals(symbol: str) -> dict[str, Any] | None:
    """Return cached fundamentals if fetched less than 24 hours ago."""
    conn = _get_connection()
    result = conn.execute(
        "SELECT data, fetched_at FROM fundamentals WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()

    if result is None:
        return None

    data_json, fetched_at = result
    if (
        datetime.now(timezone.utc) - fetched_at.replace(tzinfo=timezone.utc)
        > _FUNDAMENTALS_TTL
    ):
        return None

    return json.loads(data_json) if isinstance(data_json, str) else data_json


def cache_fundamentals(symbol: str, data: dict[str, Any]) -> None:
    """Upsert fundamentals data into the cache."""
    conn = _get_connection()
    # Store naive UTC: DuckDB TIMESTAMP is tz-naive, so an aware value gets
    # skewed to session-local time and readers reinterpret it as UTC (#144).
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    conn.execute(
        """
        INSERT OR REPLACE INTO fundamentals (symbol, data, fetched_at)
        VALUES (?, ?::JSON, ?)
        """,
        [symbol.upper(), json.dumps(data), now],
    )


def get_fundamentals_fetched_at(symbol: str) -> datetime | None:
    """Return the fetched_at timestamp for cached fundamentals, ignoring TTL.

    Used by the MarketEnvelope to compute data freshness.
    Returns a timezone-aware UTC datetime, or None if not cached.
    """
    conn = _get_connection()
    result = conn.execute(
        "SELECT fetched_at FROM fundamentals WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()
    if result is None:
        return None
    return result[0].replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# ETF snapshot cache
# ---------------------------------------------------------------------------


def save_etf_snapshot(rows: list[dict], built_at) -> None:
    """Replace all ETF snapshot rows with fresh data (atomic via transaction)."""
    conn = _get_connection()
    with _lock:
        conn.execute("BEGIN")
        try:
            conn.execute("DELETE FROM etf_snapshot")
            for row in rows:
                conn.execute(
                    """
                    INSERT INTO etf_snapshot
                        (symbol, name, group_name, built_at, daily, intra, d5, d20,
                         atr_pct, dist_sma50_atr, rs, abc, long_etfs, short_etfs, rrs_chart)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        row["symbol"].upper(),
                        row.get("name"),
                        row["group_name"],
                        built_at,
                        row.get("daily"),
                        row.get("intra"),
                        row.get("d5"),
                        row.get("d20"),
                        row.get("atr_pct"),
                        row.get("dist_sma50_atr"),
                        row.get("rs"),
                        row.get("abc"),
                        json.dumps(row.get("long_etfs", [])),
                        json.dumps(row.get("short_etfs", [])),
                        json.dumps(row.get("rrs_chart", [])),
                    ],
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise


def get_etf_snapshot() -> dict | None:
    """Return full ETF snapshot grouped by category, or None if empty."""
    conn = _get_connection()
    rows = conn.execute(
        """
        SELECT symbol, name, group_name, built_at, daily, intra, d5, d20,
               atr_pct, dist_sma50_atr, rs, abc, long_etfs, short_etfs, rrs_chart
        FROM etf_snapshot
        ORDER BY group_name, symbol
        """
    ).fetchall()

    if not rows:
        return None

    built_at = rows[0][3]
    groups: dict[str, list] = {}
    col_ranges: dict[str, dict] = {}

    for row in rows:
        (
            sym,
            name,
            grp,
            _,
            daily,
            intra,
            d5,
            d20,
            atr_pct,
            dist,
            rs,
            abc,
            longs,
            shorts,
            chart,
        ) = row
        item = {
            "ticker": sym,
            "name": name,
            "daily": daily,
            "intra": intra,
            "5d": d5,
            "20d": d20,
            "atr_pct": atr_pct,
            "dist_sma50_atr": dist,
            "rs": rs,
            "abc": abc,
            "long": json.loads(longs) if longs else [],
            "short": json.loads(shorts) if shorts else [],
            "rrs_chart": json.loads(chart) if chart else [],
        }
        groups.setdefault(grp, []).append(item)

    for grp, items in groups.items():

        def _range(key):
            vals = [i[key] for i in items if i.get(key) is not None]
            return [min(vals), max(vals)] if vals else [-10, 10]

        col_ranges[grp] = {
            "daily": _range("daily"),
            "intra": _range("intra"),
            "5d": _range("5d"),
            "20d": _range("20d"),
        }

    return {
        "built_at": built_at.isoformat()
        if hasattr(built_at, "isoformat")
        else str(built_at),
        "groups": groups,
        "column_ranges": col_ranges,
    }


# ---------------------------------------------------------------------------
# ETF holdings cache  (24h TTL)
# ---------------------------------------------------------------------------

_HOLDINGS_TTL = timedelta(hours=24)


def get_etf_holdings(symbol: str) -> list[dict] | None:
    """Return cached ETF holdings if < 24 hours old."""
    conn = _get_connection()
    result = conn.execute(
        "SELECT data, fetched_at FROM etf_holdings WHERE symbol = ?",
        [symbol.upper()],
    ).fetchone()

    if result is None:
        return None

    data_json, fetched_at = result
    if (
        datetime.now(timezone.utc) - fetched_at.replace(tzinfo=timezone.utc)
        > _HOLDINGS_TTL
    ):
        return None

    return json.loads(data_json) if isinstance(data_json, str) else data_json


def save_etf_holdings(symbol: str, data: list[dict]) -> None:
    """Upsert ETF holdings into cache."""
    conn = _get_connection()
    # Store naive UTC: DuckDB TIMESTAMP is tz-naive, so an aware value gets
    # skewed to session-local time and readers reinterpret it as UTC (#144).
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    conn.execute(
        """
        INSERT OR REPLACE INTO etf_holdings (symbol, data, fetched_at)
        VALUES (?, ?, ?)
        """,
        [symbol.upper(), json.dumps(data), now],
    )


# ---------------------------------------------------------------------------
# Prediction markets (Polymarket / Kalshi)
# ---------------------------------------------------------------------------

_PREDICTION_TTL = timedelta(minutes=5)


def cache_prediction_market(
    platform: str, market_id: str, data: dict[str, Any]
) -> None:
    """Upsert a normalized prediction-market dict into the cache."""
    conn = _get_connection()
    # Store naive UTC: DuckDB converts tz-aware datetimes to the session's
    # local timezone on insert, which breaks the naive-UTC read-side compare.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    conn.execute(
        """
        INSERT OR REPLACE INTO prediction_markets_cache (platform, market_id, data, fetched_at)
        VALUES (?, ?, ?::JSON, ?)
        """,
        [platform, market_id, json.dumps(data), now],
    )


def get_cached_prediction_market(
    platform: str, market_id: str
) -> dict[str, Any] | None:
    """Return a cached prediction market within TTL, else None."""
    conn = _get_connection()
    result = conn.execute(
        """
        SELECT data, fetched_at FROM prediction_markets_cache
        WHERE platform = ? AND market_id = ?
        """,
        [platform, market_id],
    ).fetchone()
    if result is None:
        return None
    data_json, fetched_at = result
    if (
        datetime.now(timezone.utc) - fetched_at.replace(tzinfo=timezone.utc)
        > _PREDICTION_TTL
    ):
        return None
    return json.loads(data_json) if isinstance(data_json, str) else data_json


def get_prediction_market_fetched_at(platform: str, market_id: str) -> datetime | None:
    """Return fetched_at for a cached prediction market, ignoring TTL."""
    conn = _get_connection()
    result = conn.execute(
        "SELECT fetched_at FROM prediction_markets_cache WHERE platform = ? AND market_id = ?",
        [platform, market_id],
    ).fetchone()
    if result is None:
        return None
    return result[0].replace(tzinfo=timezone.utc)


def append_prediction_snapshot(market: dict[str, Any]) -> None:
    """Append a time-series row for a normalized prediction-market dict."""
    conn = _get_connection()
    conn.execute(
        """
        INSERT INTO prediction_market_snapshots
            (platform, market_id, ts, question, yes_bid, yes_ask, no_bid, no_ask,
             last_price, volume, liquidity)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            market["platform"],
            market["market_id"],
            datetime.now(timezone.utc).replace(tzinfo=None),
            market.get("question"),
            market.get("yes_bid"),
            market.get("yes_ask"),
            market.get("no_bid"),
            market.get("no_ask"),
            market.get("last_price"),
            market.get("volume"),
            market.get("liquidity"),
        ],
    )


def record_arbitrage_scan(opportunities: list[dict[str, Any]]) -> None:
    """Append one scan's opportunity rows, tagged with a shared scan_id."""
    conn = _get_connection()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    scan_id = now.isoformat()
    # Even an empty scan writes its marker row-set boundary implicitly:
    # get_latest_arbitrage_scan returns [] when the newest scan had no rows.
    if not opportunities:
        conn.execute(
            """
            INSERT INTO arbitrage_opportunities (scan_id, detected_at, buy_platform,
                sell_platform, buy_market_id, sell_market_id, is_actionable)
            VALUES (?, ?, '', '', '', '', FALSE)
            """,
            [scan_id, now],
        )
        return
    for opp in opportunities:
        conn.execute(
            """
            INSERT INTO arbitrage_opportunities (
                scan_id, detected_at, buy_platform, sell_platform,
                buy_market_id, sell_market_id, buy_question, sell_question,
                buy_price, sell_price, profit_pct, max_size_usd,
                liquidity_score, spread_quality, match_similarity,
                annualized_return_pct, risk_adjusted_score, is_actionable
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                scan_id,
                now,
                opp["buy_platform"],
                opp["sell_platform"],
                opp["buy_market_id"],
                opp["sell_market_id"],
                opp.get("buy_question"),
                opp.get("sell_question"),
                opp.get("buy_price"),
                opp.get("sell_price"),
                opp.get("profit_pct"),
                opp.get("max_size_usd"),
                opp.get("liquidity_score"),
                opp.get("spread_quality"),
                opp.get("match_similarity"),
                opp.get("annualized_return_pct"),
                opp.get("risk_adjusted_score"),
                opp.get("is_actionable", False),
            ],
        )


def get_latest_arbitrage_scan() -> list[dict[str, Any]]:
    """Return the most recent scan's opportunity rows (empty scan -> [])."""
    conn = _get_connection()
    latest = conn.execute("SELECT MAX(scan_id) FROM arbitrage_opportunities").fetchone()
    if latest is None or latest[0] is None:
        return []
    rows = conn.execute(
        """
        SELECT scan_id, detected_at, buy_platform, sell_platform, buy_market_id,
               sell_market_id, buy_question, sell_question, buy_price, sell_price,
               profit_pct, max_size_usd, liquidity_score, spread_quality,
               match_similarity, annualized_return_pct, risk_adjusted_score,
               is_actionable
        FROM arbitrage_opportunities
        WHERE scan_id = ? AND buy_platform != ''
        ORDER BY profit_pct DESC
        """,
        [latest[0]],
    ).fetchall()
    columns = [
        "scan_id",
        "detected_at",
        "buy_platform",
        "sell_platform",
        "buy_market_id",
        "sell_market_id",
        "buy_question",
        "sell_question",
        "buy_price",
        "sell_price",
        "profit_pct",
        "max_size_usd",
        "liquidity_score",
        "spread_quality",
        "match_similarity",
        "annualized_return_pct",
        "risk_adjusted_score",
        "is_actionable",
    ]
    return [dict(zip(columns, row)) for row in rows]

"""Market data, macro, SEC filings, stock metrics, and DuckDB SQL tools."""

import asyncio
import logging
import re
import sys

from app.lib import market_data
from app.lib.agent.builtin_tools.common import (
    _BATCH_CONCURRENCY,
    _FUNDAMENTALS_TTL_SECONDS,
    _MAX_BATCH_SERIES,
    _MAX_BATCH_SYMBOLS,
    _QUOTE_TTL_SECONDS,
    _envelope_result,
    _normalize_batch_ids,
    _run_batch,
)
from app.lib.agent.market_envelope import wrap_market_result
from app.lib.agent.tool_protocol import ToolContext, ToolResult

logger = logging.getLogger(__name__)


def _get_market_query_connection():
    pkg = sys.modules.get("app.lib.agent.builtin_tools")
    if pkg is not None and hasattr(pkg, "_get_market_query_connection"):
        return pkg._get_market_query_connection()
    from app.lib.agent.builtin_tools.common import _get_market_query_connection as _default
    return _default()

async def handle_get_quote(input: dict, ctx: ToolContext) -> ToolResult:
    """Get real-time quote(s) with 200-day moving average (single or batch)."""
    is_batch, symbols = _normalize_batch_ids(
        input.get("symbol"), input.get("symbols"), cap=_MAX_BATCH_SYMBOLS
    )
    if not symbols:
        return ToolResult(error="stocks operation 'quote' requires symbol or symbols.")

    if not is_batch:
        symbol = symbols[0]
        quote_env = await asyncio.to_thread(market_data.get_quote, symbol)
        if quote_env["data"] is None:
            return ToolResult(
                error=quote_env["meta"].get("error") or "Quote unavailable"
            )
        ma_env = await asyncio.to_thread(market_data.get_ma_200, symbol)
        data = {**quote_env["data"], "symbol": symbol, "ma_200": ma_env["data"]}
        return ToolResult(output={"data": data, "meta": quote_env["meta"]})

    def _fetch_one(sym: str):
        q = market_data.get_quote(sym)
        if q["data"] is None:
            return q, None
        return q, market_data.get_ma_200(sym)

    pairs = await _run_batch(symbols, _fetch_one)
    rows: list[dict] = []
    errors: dict[str, str] = {}
    meta = None
    for sym, (q_env, ma_env) in pairs:
        if q_env["data"] is None:
            errors[sym] = q_env["meta"].get("error") or "Quote unavailable"
            continue
        if meta is None:
            meta = dict(q_env["meta"])
        rows.append(
            {
                **q_env["data"],
                "symbol": sym,
                "ma_200": ma_env["data"] if ma_env else None,
            }
        )
    if not rows:
        return ToolResult(error=f"Quotes unavailable: {errors}")
    meta["symbol"] = ",".join(symbols)
    return ToolResult(
        output={
            "data": {
                "symbols": symbols,
                "rows": rows,
                "count": len(rows),
                "errors": errors,
            },
            "meta": meta,
        }
    )


async def handle_get_fundamentals(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch company fundamentals (profile, valuation, margins, balance sheet)."""
    symbol = input["symbol"].upper()
    env = await asyncio.to_thread(market_data.get_fundamentals, symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error") or f"Fundamentals unavailable for {symbol}"
        )
    return ToolResult(output=env)


async def handle_get_earnings(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch quarterly earnings history (EPS/revenue actuals)."""
    symbol = input["symbol"].upper()
    env = await asyncio.to_thread(market_data.get_earnings, symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error") or f"Earnings unavailable for {symbol}"
        )
    return ToolResult(output=env)


async def handle_get_insider_trades(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch SEC Form 4 insider transactions and 3-month summary."""
    symbol = input["symbol"].upper()
    env = await asyncio.to_thread(market_data.get_insider_trading, symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error")
            or f"Insider trading data unavailable for {symbol}"
        )
    return ToolResult(output=env)

_MAX_DAILY_HISTORY_MONTHS = 24
_MAX_HISTORY_MONTHS = 600


async def handle_get_price_history(input: dict, ctx: ToolContext) -> ToolResult:
    """Price history: 6 months daily by default; up to 50y weekly/monthly (#313).
    Supports single ``symbol`` or batch ``symbols[]`` (up to 15).
    """
    is_batch, symbols = _normalize_batch_ids(
        input.get("symbol"), input.get("symbols"), cap=_MAX_BATCH_SYMBOLS
    )
    if not symbols:
        return ToolResult(
            error="stocks operation 'history' requires symbol or symbols."
        )
    months = max(1, min(int(input.get("months") or 6), _MAX_HISTORY_MONTHS))
    interval = input.get("interval") or "1d"
    adjusted = bool(input.get("adjusted", False))
    if interval == "1d" and months > _MAX_DAILY_HISTORY_MONTHS:
        return ToolResult(
            error=(
                f"Daily history is capped at {_MAX_DAILY_HISTORY_MONTHS} months. "
                "Use interval='1mo' (or '1wk') for longer spans."
            )
        )
    if not is_batch:
        symbol = symbols[0]
        env = await asyncio.to_thread(
            market_data.get_history,
            symbol,
            months=months,
            interval=interval,
            adjusted=adjusted,
        )
        if env["data"] is None:
            return ToolResult(
                error=env["meta"].get("error") or "History unavailable"
            )
        rows = env["data"]
        return ToolResult(
            output={
                "data": {
                    "symbol": symbol,
                    "interval": interval,
                    "adjusted": adjusted,
                    "data": rows,
                    "count": len(rows),
                },
                "meta": env["meta"],
            }
        )

    pairs = await _run_batch(
        symbols,
        lambda sym: market_data.get_history(
            sym, months=months, interval=interval, adjusted=adjusted
        ),
    )
    rows: list[dict] = []
    errors: dict[str, str] = {}
    meta = None
    for sym, env in pairs:
        if env["data"] is None:
            errors[sym] = env["meta"].get("error") or "History unavailable"
            continue
        if meta is None:
            meta = dict(env["meta"])
        for row in env["data"]:
            rows.append({"symbol": sym, **row})
    if not rows:
        return ToolResult(error=f"History unavailable: {errors}")
    meta["symbol"] = ",".join(symbols)
    return ToolResult(
        output={
            "data": {
                "symbols": symbols,
                "interval": interval,
                "adjusted": adjusted,
                "rows": rows,
                "count": len(rows),
                "errors": errors,
            },
            "meta": meta,
        }
    )

async def handle_macro_series(input: dict, ctx: ToolContext) -> ToolResult:
    """FRED observations for one series or a batch of series_ids (#313)."""
    is_batch, sids = _normalize_batch_ids(
        input.get("series_id"), input.get("series_ids"), cap=_MAX_BATCH_SERIES
    )
    if not sids:
        return ToolResult(
            error="macro operation 'series' requires series_id or series_ids."
        )
    start = input.get("start")
    end = input.get("end")
    frequency = input.get("frequency")
    if not is_batch:
        return _envelope_result(
            await asyncio.to_thread(
                market_data.get_fred_series,
                sids[0],
                start=start,
                end=end,
                frequency=frequency,
            )
        )

    pairs = await _run_batch(
        sids,
        lambda sid: market_data.get_fred_series(
            sid, start=start, end=end, frequency=frequency
        ),
    )
    rows: list[dict] = []
    errors: dict[str, str] = {}
    meta = None
    for sid, env in pairs:
        if env["data"] is None:
            errors[sid] = env["meta"].get("error") or "FRED series unavailable"
            continue
        if meta is None:
            meta = dict(env["meta"])
        for obs in env["data"].get("observations") or []:
            rows.append({"series_id": sid, **obs})
    if not rows:
        # Preserve clear missing-key error message if all failed for missing key
        first_err = next(iter(errors.values()), "FRED series unavailable")
        return ToolResult(error=first_err)
    meta["symbol"] = ",".join(sids)
    return ToolResult(
        output={
            "data": {
                "series_ids": sids,
                "rows": rows,
                "count": len(rows),
                "errors": errors,
            },
            "meta": meta,
        }
    )


async def handle_macro_search(input: dict, ctx: ToolContext) -> ToolResult:
    """Search FRED for series ids (#313)."""
    return _envelope_result(await asyncio.to_thread(market_data.search_fred, input["query"]))


async def handle_filings_list(input: dict, ctx: ToolContext) -> ToolResult:
    """List recent SEC EDGAR filings (10-K, 10-Q, 8-K, etc.) for one symbol."""
    return _envelope_result(
        await asyncio.to_thread(
            market_data.get_sec_filings,
            input["symbol"],
            forms=input.get("forms"),
            limit=int(input.get("limit") or 10),
        )
    )


async def handle_filings_facts(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch multi-year standardized GAAP financials from SEC XBRL companyfacts."""
    return _envelope_result(
        await asyncio.to_thread(
            market_data.get_sec_xbrl_facts,
            input["symbol"],
            metrics=input.get("metrics"),
            years=int(input.get("years") or 5),
            period=input.get("period") or "both",
        )
    )


async def handle_filings_read(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch and clean text (or a named Item section) from a specific SEC filing."""
    return _envelope_result(
        await asyncio.to_thread(
            market_data.read_sec_filing,
            input["symbol"],
            accession_number=input.get("accession_number"),
            form=input.get("form") or "10-K",
            section=input.get("section"),
            max_chars=int(input.get("max_chars") or 40_000),
        )
    )


def _single_stock_metrics(symbol: str, sections: list[str] | None) -> tuple[dict | None, dict]:
    perf_env = market_data.get_performance(symbol)
    if perf_env["data"] is None:
        return None, perf_env["meta"]

    tech_env = market_data.get_technicals(symbol)
    valuation = None
    fund_env = market_data.get_fundamentals(symbol)
    if fund_env["data"] is not None:
        f = fund_env["data"]
        valuation = {
            "pe": f.get("pe_ratio"),
            "mktcap": f.get("market_cap"),
            "div_yield": f.get("dividend_yield"),
        }

    data = {
        "symbol": symbol,
        "performance": perf_env["data"],
        "technicals": tech_env["data"],
        "valuation": valuation,
    }
    if sections:
        data = {k: v for k, v in data.items() if k == "symbol" or k in sections}
    return data, perf_env["meta"]


async def handle_get_stock_metrics(input: dict, ctx: ToolContext) -> ToolResult:
    """Composite per-stock metrics: {performance, technicals, valuation}.

    Supports single ``symbol`` or batch ``symbols[]`` (up to 15).
    """
    is_batch, symbols = _normalize_batch_ids(
        input.get("symbol"), input.get("symbols"), cap=_MAX_BATCH_SYMBOLS
    )
    if not symbols:
        return ToolResult(
            error="stocks operation 'metrics' requires symbol or symbols."
        )
    sections = input.get("sections")

    if not is_batch:
        data, meta = await asyncio.to_thread(_single_stock_metrics, symbols[0], sections)
        if data is None:
            return ToolResult(error=meta.get("error") or "Metrics unavailable")
        return ToolResult(output={"data": data, "meta": meta})

    pairs = await _run_batch(
        symbols, lambda sym: _single_stock_metrics(sym, sections)
    )
    rows: list[dict] = []
    errors: dict[str, str] = {}
    meta = None
    for sym, (data, m) in pairs:
        if data is None:
            errors[sym] = m.get("error") or "Metrics unavailable"
            continue
        if meta is None:
            meta = dict(m)
        rows.append(data)
    if not rows:
        return ToolResult(error=f"Metrics unavailable: {errors}")
    meta["symbol"] = ",".join(symbols)
    return ToolResult(
        output={
            "data": {
                "symbols": symbols,
                "rows": rows,
                "count": len(rows),
                "errors": errors,
            },
            "meta": meta,
        }
    )


async def handle_search_symbol(input: dict, ctx: ToolContext) -> ToolResult:
    """Search for symbols via Yahoo Finance."""
    query = input["query"]
    try:
        import yfinance as yf

        results = await asyncio.to_thread(yf.Search, query, max_results=10)
        quotes = results.quotes or []
        if not quotes:
            return ToolResult(output={"results": [], "message": "No results found"})
        return ToolResult(
            output=[
                {
                    "symbol": q.get("symbol"),
                    "name": q.get("longname") or q.get("shortname") or "",
                    "exchange": q.get("exchDisp") or q.get("exchange"),
                    "type": q.get("typeDisp") or q.get("quoteType"),
                }
                for q in quotes
                if q.get("symbol")
            ]
        )
    except Exception as e:
        return ToolResult(error=f"Search failed: {str(e)}")

async def handle_query_market_data(input: dict, ctx: ToolContext) -> ToolResult:
    """Execute a read-only SQL query against the DuckDB market data cache."""
    query = input["query"].strip()

    # Only allow SELECT queries
    first_keyword = query.split()[0].upper() if query else ""
    if first_keyword not in ("SELECT", "WITH", "EXPLAIN"):
        return ToolResult(
            error="Only SELECT queries are allowed. INSERT/UPDATE/DELETE/DROP are not permitted."
        )

    # Block dangerous keywords even within CTEs
    dangerous = re.search(
        r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|ATTACH|PRAGMA|COPY|EXPORT)\b",
        query,
        re.IGNORECASE,
    )
    if dangerous:
        return ToolResult(
            error=f"Query contains forbidden keyword: {dangerous.group(0)}. Only read-only queries are allowed."
        )

    try:
        conn = _get_market_query_connection()
        result = conn.execute(query).fetchall()
        columns = [desc[0] for desc in conn.description]

        rows = []
        for row in result[:500]:  # Limit to 500 rows
            row_dict = {}
            for col, val in zip(columns, row):
                if hasattr(val, "isoformat"):
                    val = val.isoformat()
                row_dict[col] = val
            rows.append(row_dict)

        return ToolResult(
            output={
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "truncated": len(result) > 500,
            }
        )
    except Exception as e:
        return ToolResult(error=f"Query failed: {str(e)}")

async def handle_get_market_internals(input: dict, ctx: ToolContext) -> ToolResult:
    """Regime composite (schema A) — breadth over the user's watchlists (#181)."""
    from app.lib import market_internals

    symbols = market_internals.user_breadth_symbols(ctx.db, ctx.user_id)
    output = await asyncio.to_thread(
        market_internals.compute_regime,
        symbols,
        f"__regime__:{ctx.user_id}",
    )
    return ToolResult(output=output)

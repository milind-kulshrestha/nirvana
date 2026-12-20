"""Builtin tool handlers ported to the Tool protocol (P1).

Each handler is a standalone async function registered into a ToolRegistry
via build_builtin_registry().
"""

import asyncio
import ipaddress
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel

from app.lib.agent.result_models import BUILTIN_RESULT_MODELS, UntypedToolResult
from app.lib.agent.state_patch import PatchOp, StatePatch
from app.lib.agent.undo import watchlist_snapshot
from app.lib.agent.tool_protocol import (
    Tool,
    ToolHandler,
    ToolResult,
    ToolClassification,
    ToolContext,
)
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.market_envelope import wrap_market_result
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.models.pending_action import PendingAction
from app.models.memory_fact import MemoryFact
from app.lib import market_data
from app.lib.portfolio_match import resolve_accounts
from app.config import settings

logger = logging.getLogger(__name__)

_NIRVANA_DIR = Path.home() / ".nirvana"
_HEARTBEAT_PATH = _NIRVANA_DIR / "HEARTBEAT.md"


def _get_market_query_connection():
    """Share the process-wide market-cache connection for read-only queries.

    DuckDB forbids opening the same file with a different config in one process,
    and market_cache already holds a read-write handle — so opening a separate
    ``read_only=True`` connection here crashes with "Can't open a connection to
    same database file with a different configuration" (seen in the turn logs).
    ``.cursor()`` shares that handle with isolated query state; the SELECT-only
    guard in ``handle_query_market_data`` stays the real read-only enforcement.
    """
    from app.lib import market_cache

    return market_cache._get_connection().cursor()


# TTL constants matching market_cache.py
_QUOTE_TTL_SECONDS = 900  # 15 minutes
_FUNDAMENTALS_TTL_SECONDS = 86400  # 24 hours


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


_MAX_BATCH_SYMBOLS = 15
_MAX_BATCH_SERIES = 10
_BATCH_CONCURRENCY = 5


def _normalize_batch_ids(
    single: str | None, batch: list[str] | None, *, cap: int
) -> tuple[bool, list[str]]:
    """Return ``(is_batch, normalized_upper_list)`` with order-preserving dedup."""
    if isinstance(batch, list) and batch:
        seen: set[str] = set()
        out: list[str] = []
        for raw in batch:
            s = str(raw or "").strip().upper()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return True, out[:cap]
    if isinstance(single, str) and single.strip():
        return False, [single.strip().upper()]
    return False, []


async def _run_batch(items: list[str], fn):
    sem = asyncio.Semaphore(_BATCH_CONCURRENCY)

    async def _one(item: str):
        async with sem:
            return item, await asyncio.to_thread(fn, item)

    return await asyncio.gather(*(_one(i) for i in items))


async def handle_get_quote(input: dict, ctx: ToolContext) -> ToolResult:
    """Get real-time quote(s) with 200-day moving average (single or batch)."""
    is_batch, symbols = _normalize_batch_ids(
        input.get("symbol"), input.get("symbols"), cap=_MAX_BATCH_SYMBOLS
    )
    if not symbols:
        return ToolResult(error="stocks operation 'quote' requires symbol or symbols.")

    if not is_batch:
        symbol = symbols[0]
        quote_env = market_data.get_quote(symbol)
        if quote_env["data"] is None:
            return ToolResult(
                error=quote_env["meta"].get("error") or "Quote unavailable"
            )
        ma_env = market_data.get_ma_200(symbol)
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
    env = market_data.get_fundamentals(symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error") or f"Fundamentals unavailable for {symbol}"
        )
    return ToolResult(output=env)


async def handle_get_earnings(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch quarterly earnings history (EPS/revenue actuals)."""
    symbol = input["symbol"].upper()
    env = market_data.get_earnings(symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error") or f"Earnings unavailable for {symbol}"
        )
    return ToolResult(output=env)


async def handle_get_insider_trades(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch SEC Form 4 insider transactions and 3-month summary."""
    symbol = input["symbol"].upper()
    env = market_data.get_insider_trading(symbol)
    if env["data"] is None:
        return ToolResult(
            error=env["meta"].get("error")
            or f"Insider trading data unavailable for {symbol}"
        )
    return ToolResult(output=env)


async def handle_calendar(input: dict, ctx: ToolContext) -> ToolResult:
    """Query upcoming/recent calendar events (earnings, dividends, macro)."""
    from datetime import date, timedelta

    from app.models.calendar_event import CalendarEvent
    from app.models.portfolio_position import PortfolioPosition

    days_ahead = max(0, min(int(input.get("days_ahead", 14)), 90))
    days_back = max(0, min(int(input.get("days_back", 0)), 30))
    today = date.today()
    start_date = today - timedelta(days=days_back)
    end_date = today + timedelta(days=days_ahead)

    q = ctx.db.query(CalendarEvent).filter(
        CalendarEvent.event_date >= start_date,
        CalendarEvent.event_date <= end_date,
    )
    if input.get("event_type"):
        q = q.filter(CalendarEvent.event_type == input["event_type"])
    if input.get("symbol"):
        q = q.filter(CalendarEvent.ticker == input["symbol"].upper())

    rows = q.order_by(CalendarEvent.event_date.asc(), CalendarEvent.id.asc()).all()

    if input.get("holdings_only"):
        wl_syms = {
            r[0].upper()
            for r in ctx.db.query(WatchlistItem.symbol)
            .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
            .filter(Watchlist.user_id == ctx.user_id)
            .distinct()
            .all()
            if r[0]
        }
        try:
            pf_syms = {
                r[0].upper()
                for r in ctx.db.query(PortfolioPosition.symbol).distinct().all()
                if r[0] and "*" not in r[0] and " " not in r[0]
            }
        except Exception:
            pf_syms = set()
        universe = wl_syms | pf_syms
        rows = [r for r in rows if r.ticker is None or r.ticker.upper() in universe]

    events = [
        {
            "id": r.id,
            "event_date": r.event_date.isoformat(),
            "event_type": r.event_type,
            "title": r.title,
            "ticker": r.ticker,
            "importance": r.importance,
            "source": r.source,
            "details": r.meta_json,
        }
        for r in rows[:100]
    ]
    return ToolResult(
        output={
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "count": len(events),
            "events": events,
        }
    )


def _serialize_alert_for_tool(alert) -> dict:
    return {
        "id": alert.id,
        "symbol": alert.symbol,
        "condition_type": alert.condition_type,
        "params": alert.params or {},
        "repeat": bool(alert.repeat),
        "status": alert.status,
        "message": alert.message,
        "on_trigger": alert.on_trigger or "notify",
        "on_trigger_prompt": alert.on_trigger_prompt,
        "on_trigger_view_slug": alert.on_trigger_view_slug,
        "last_triggered_at": (
            alert.last_triggered_at.isoformat() if alert.last_triggered_at else None
        ),
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
    }


async def handle_alerts_list(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import list_alerts

    rows = list_alerts(ctx.db, user_id=ctx.user_id)
    if input.get("symbol"):
        sym = input["symbol"].upper()
        rows = [r for r in rows if r.symbol.upper() == sym]
    if input.get("status"):
        rows = [r for r in rows if r.status == input["status"]]
    return ToolResult(
        output={
            "count": len(rows),
            "alerts": [_serialize_alert_for_tool(r) for r in rows],
        }
    )


async def handle_alerts_create(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.registry import UnknownConditionError
    from app.lib.alerts.service import create_alert

    params = dict(input.get("params") or {})
    if "threshold" in input and "threshold" not in params:
        params["threshold"] = input["threshold"]
    try:
        alert = create_alert(
            ctx.db,
            user_id=ctx.user_id,
            symbol=input["symbol"],
            condition_type=input["condition_type"],
            params=params,
            repeat=bool(input.get("repeat", False)),
            message=input.get("message"),
            on_trigger=input.get("on_trigger", "notify"),
            on_trigger_prompt=input.get("on_trigger_prompt"),
            on_trigger_view_slug=input.get("on_trigger_view_slug"),
        )
    except (UnknownConditionError, ValueError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_update(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.registry import UnknownConditionError
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    kwargs: dict = {}
    if "params" in input:
        kwargs["params"] = input["params"]
    elif "threshold" in input:
        kwargs["params"] = {"threshold": input["threshold"]}
    if "message" in input:
        kwargs["message"] = input["message"]
    if "repeat" in input:
        kwargs["repeat"] = input["repeat"]
    if "on_trigger" in input:
        kwargs["on_trigger"] = input["on_trigger"]
    if "on_trigger_prompt" in input:
        kwargs["on_trigger_prompt"] = input["on_trigger_prompt"]
    if "on_trigger_view_slug" in input:
        kwargs["on_trigger_view_slug"] = input["on_trigger_view_slug"]
    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), **kwargs
        )
    except (AlertNotFoundError, UnknownConditionError, ValueError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_rearm(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), rearm=True
        )
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {input['alert_id']} not found")
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_disable(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), disable=True
        )
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {input['alert_id']} not found")
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_delete(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, delete_alert

    alert_id = int(input["alert_id"])
    try:
        delete_alert(ctx.db, user_id=ctx.user_id, alert_id=alert_id)
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {alert_id} not found")
    return ToolResult(output={"alert_id": alert_id, "status": "deleted"})


async def handle_workspace_delete(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.files import views as views_lib
    from app.lib.files.base import SlugError

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="workspace delete requires 'slug'")
    try:
        deleted = views_lib.delete_view(slug)
    except SlugError as exc:
        return ToolResult(error=str(exc))
    if not deleted:
        return ToolResult(error=f"View '{slug}' not found")
    return ToolResult(output={"slug": slug, "status": "deleted"})


async def handle_workspace_run(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib import views_runner

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="workspace run requires 'slug'")
    try:
        run = views_runner.start_view_run(slug)
    except (views_runner.NoWorkflowError, views_runner.RunInProgressError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(
        output={"slug": slug, "run_id": run.run_id, "status": run.status}
    )


async def handle_delete_script(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.agent import scripts as scripts_mod

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="delete_script requires 'slug'")
    try:
        deleted = scripts_mod.delete_script(slug)
    except ValueError as exc:
        return ToolResult(error=str(exc))
    if not deleted:
        return ToolResult(error=f"Script '{slug}' not found")
    return ToolResult(output={"slug": slug, "status": "deleted"})


async def handle_list_scheduled_jobs(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.scheduler import scheduler
    from app.routes.scheduler import _classify

    jobs = []
    for job in scheduler.get_jobs():
        nrt = getattr(job, "next_run_time", None)
        jobs.append(
            {
                "id": job.id,
                "name": job.name or job.id,
                "type": _classify(job.id),
                "next_run_time": nrt.isoformat() if nrt else None,
                "trigger": str(job.trigger),
            }
        )
    jobs.sort(key=lambda j: (j["type"] != "agentic", j["next_run_time"] or ""))
    return ToolResult(output={"count": len(jobs), "jobs": jobs})


async def handle_get_watchlists(input: dict, ctx: ToolContext) -> ToolResult:
    """List user's watchlists with item counts."""
    watchlists = ctx.db.query(Watchlist).filter(Watchlist.user_id == ctx.user_id).all()
    return ToolResult(
        output=[
            {
                "id": w.id,
                "name": w.name,
                "item_count": len(w.items),
                "created_at": w.created_at.isoformat(),
            }
            for w in watchlists
        ]
    )


async def handle_get_watchlist_items(input: dict, ctx: ToolContext) -> ToolResult:
    """Get all stocks in a watchlist with current quotes."""
    watchlist_id = input["watchlist_id"]
    watchlist = (
        ctx.db.query(Watchlist)
        .filter(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == ctx.user_id,
        )
        .first()
    )
    if not watchlist:
        return ToolResult(error="Watchlist not found")

    items = []
    for item in watchlist.items:
        env = market_data.get_quote(item.symbol)
        if env["data"] is None:
            items.append(
                {
                    "symbol": item.symbol,
                    "error": env["meta"].get("error") or "Failed to fetch quote",
                }
            )
        else:
            items.append({"symbol": item.symbol, **env["data"]})

    return ToolResult(
        output=wrap_market_result(
            data=items,
            symbol="watchlist",
            source="yfinance",
            ttl_seconds=_QUOTE_TTL_SECONDS,
        )
    )


# Daily rows beyond this flood the context window; longer spans go weekly/monthly.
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
        env = market_data.get_history(
            symbol, months=months, interval=interval, adjusted=adjusted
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


def _envelope_result(env: dict) -> ToolResult:
    if env["data"] is None:
        return ToolResult(error=env["meta"].get("error") or "Data unavailable")
    return ToolResult(output=env)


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
            market_data.get_fred_series(
                sids[0], start=start, end=end, frequency=frequency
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
    return _envelope_result(market_data.search_fred(input["query"]))


async def handle_filings_list(input: dict, ctx: ToolContext) -> ToolResult:
    """List recent SEC EDGAR filings (10-K, 10-Q, 8-K, etc.) for one symbol."""
    return _envelope_result(
        market_data.get_sec_filings(
            input["symbol"],
            forms=input.get("forms"),
            limit=int(input.get("limit") or 10),
        )
    )


async def handle_filings_facts(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch multi-year standardized GAAP financials from SEC XBRL companyfacts."""
    return _envelope_result(
        market_data.get_sec_xbrl_facts(
            input["symbol"],
            metrics=input.get("metrics"),
            years=int(input.get("years") or 5),
            period=input.get("period") or "both",
        )
    )


async def handle_filings_read(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch and clean text (or a named Item section) from a specific SEC filing."""
    return _envelope_result(
        market_data.read_sec_filing(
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
        data, meta = _single_stock_metrics(symbols[0], sections)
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

        results = yf.Search(query, max_results=10)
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


async def handle_propose_action(input: dict, ctx: ToolContext) -> ToolResult:
    """Create a pending action that requires user confirmation."""
    try:
        action = PendingAction(
            user_id=ctx.user_id,
            conversation_id=input.get("_conversation_id"),
            action_type=input["action_type"],
            action_payload=input["payload"],
            status="pending",
        )
        ctx.db.add(action)
        ctx.db.commit()
        ctx.db.refresh(action)
        return ToolResult(
            output={
                "pending_action_id": action.id,
                "requires_confirmation": True,
                "description": input["description"],
                "action_type": input["action_type"],
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))


async def handle_get_user_memory(input: dict, ctx: ToolContext) -> ToolResult:
    """Get remembered facts about the user."""
    facts = ctx.db.query(MemoryFact).filter(MemoryFact.user_id == ctx.user_id).all()
    return ToolResult(
        output=[
            {"type": f.fact_type, "content": f.content, "confidence": f.confidence}
            for f in facts
        ]
    )


# Near-duplicate threshold: two facts of the same type whose contents exceed
# this difflib similarity ratio are treated as the same fact and updated in
# place rather than appended (issue #128).
_MEMORY_DEDUP_RATIO = 0.85


async def handle_remember_fact(input: dict, ctx: ToolContext) -> ToolResult:
    """Deliberately save (or update) a fact the user stated.

    Unlike automatic post-turn extraction, this is the agent acting on an
    explicit "remember X" from the user. Near-duplicates (same fact_type,
    difflib ratio > 0.85) update the existing row in place instead of appending
    a second copy, so curated memory doesn't accumulate near-identical entries.
    Every create/update writes a StateLog row.
    """
    import difflib

    from app.lib.agent import state_log
    from app.lib.agent.memory_schemas import FactType

    content = (input.get("content") or "").strip()
    if not content:
        return ToolResult(error="content is required")

    fact_type = input.get("fact_type")
    valid_types = {t.value for t in FactType}
    if fact_type not in valid_types:
        return ToolResult(
            error=f"fact_type must be one of {sorted(valid_types)}, got {fact_type!r}"
        )

    existing = (
        ctx.db.query(MemoryFact)
        .filter(
            MemoryFact.user_id == ctx.user_id,
            MemoryFact.fact_type == fact_type,
        )
        .all()
    )
    match = next(
        (
            f
            for f in existing
            if difflib.SequenceMatcher(None, f.content, content).ratio()
            > _MEMORY_DEDUP_RATIO
        ),
        None,
    )

    if match is not None:
        before = {"content": match.content}
        match.content = content
        match.conversation_id = ctx.conversation_id
        ctx.db.commit()
        ctx.db.refresh(match)
        state_log.record(
            ctx.db,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            action_type="remember_fact",
            before_snapshot=before,
            after_snapshot={"fact_id": match.id, "content": content},
            source="harness",
            trigger=ctx.trigger,
        )
        return ToolResult(
            output={
                "fact_id": match.id,
                "content": content,
                "fact_type": fact_type,
                "updated": True,
            }
        )

    fact = MemoryFact(
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        fact_type=fact_type,
        content=content,
    )
    ctx.db.add(fact)
    ctx.db.commit()
    ctx.db.refresh(fact)
    state_log.record(
        ctx.db,
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        action_type="remember_fact",
        before_snapshot=None,
        after_snapshot={"fact_id": fact.id, "content": content},
        source="harness",
        trigger=ctx.trigger,
    )
    return ToolResult(
        output={
            "fact_id": fact.id,
            "content": content,
            "fact_type": fact_type,
            "updated": False,
        }
    )


async def handle_add_model(input: dict, ctx: ToolContext) -> ToolResult:
    """Append a new model entry to the live registry in ~/.nirvana/config.json."""
    from app.lib.config_manager import config_manager
    from app.lib.agent.models import (
        _PROVIDER_CONFIG_KEY,
        get_model_registry,
    )

    model_id = (input.get("id") or "").strip()
    display_name = (input.get("display_name") or "").strip()
    provider = (input.get("provider") or "").strip()
    if not model_id or not display_name or not provider:
        return ToolResult(error="id, display_name, and provider are required")

    config_key = (input.get("config_key") or "").strip() or _PROVIDER_CONFIG_KEY.get(
        provider, f"{provider}_api_key"
    )

    registry = get_model_registry()
    if any(m["id"] == model_id for m in registry):
        return ToolResult(
            output={"id": model_id, "added": False, "reason": "already in registry"}
        )

    entry: dict = {
        "id": model_id,
        "display_name": display_name,
        "provider": provider,
        "config_key": config_key,
    }
    base_url = (input.get("base_url") or "").strip()
    if base_url:
        entry["base_url"] = base_url

    registry.append(entry)
    config_manager.set("model_registry", registry)
    return ToolResult(
        output={"id": model_id, "display_name": display_name, "added": True}
    )


async def handle_forget_fact(input: dict, ctx: ToolContext) -> ToolResult:
    """Hard-delete a remembered fact by id (destructive → requires Ask).

    Scoped to the caller's own facts so one user can't delete another's.
    Writes a StateLog row capturing the deleted content.
    """
    from app.lib.agent import state_log

    fact_id = input.get("fact_id")
    fact = (
        ctx.db.query(MemoryFact)
        .filter(MemoryFact.id == fact_id, MemoryFact.user_id == ctx.user_id)
        .first()
    )
    if fact is None:
        return ToolResult(error=f"No remembered fact with id {fact_id}")

    before = {
        "fact_id": fact.id,
        "fact_type": fact.fact_type,
        "content": fact.content,
    }
    ctx.db.delete(fact)
    ctx.db.commit()
    state_log.record(
        ctx.db,
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        action_type="forget_fact",
        before_snapshot=before,
        after_snapshot=None,
        source="harness",
        trigger=ctx.trigger,
    )
    return ToolResult(output={"fact_id": fact_id, "forgotten": True})


async def handle_create_monitor(input: dict, ctx: ToolContext) -> ToolResult:
    """Create a background price monitor by persisting an armed Alert row.

    Backed by the alerts harness (#76): the row is evaluated each scheduler tick
    via the evaluator registry. Replaces the former monitors.json sidecar so a
    created monitor actually fires.
    """
    try:
        from app.lib.alerts.service import create_alert, normalize_alert_payload

        symbol = input["symbol"].upper()
        condition = input["condition"]
        threshold = input["threshold"]
        message = input.get("message", f"{symbol} is {condition} {threshold}")

        fields = normalize_alert_payload(
            {
                "symbol": symbol,
                "condition": condition,
                "threshold": threshold,
                "message": message,
                "repeat": input.get("repeat", False),
            }
        )
        alert = create_alert(ctx.db, user_id=ctx.user_id, **fields)

        return ToolResult(
            output={
                "alert_id": alert.id,
                "symbol": alert.symbol,
                "condition": condition,
                "threshold": threshold,
                "message": alert.message,
                "status": alert.status,
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))


async def handle_export_report(input: dict, ctx: ToolContext) -> ToolResult:
    """Export a markdown analysis report to disk."""
    try:
        title = input["title"]
        content = input["content"]
        filename = input.get("filename")

        if not filename:
            safe_title = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{safe_title}_{timestamp}.md"

        # Ensure filename is safe (no path traversal)
        filename = Path(filename).name

        exports_dir = _NIRVANA_DIR / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)

        file_path = exports_dir / filename
        report_content = f"# {title}\n\n*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n{content}"
        file_path.write_text(report_content)

        return ToolResult(
            output={
                "filename": filename,
                "path": str(file_path),
                "size_bytes": file_path.stat().st_size,
                "status": "exported",
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))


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


async def handle_heartbeat(input: dict, ctx: ToolContext) -> ToolResult:
    """View or update the heartbeat monitoring checklist."""
    action = input["action"]
    try:
        if action == "view":
            if not _HEARTBEAT_PATH.exists():
                return ToolResult(
                    output="No heartbeat configured yet. Use 'update' action to create one."
                )
            return ToolResult(output=_HEARTBEAT_PATH.read_text())
        elif action == "update":
            content = input.get("content", "")
            _NIRVANA_DIR.mkdir(parents=True, exist_ok=True)
            _HEARTBEAT_PATH.write_text(content)
            return ToolResult(
                output=f"Heartbeat checklist updated ({len(content)} chars)."
            )
        return ToolResult(error=f"Unknown heartbeat action: {action}")
    except Exception as e:
        return ToolResult(error=str(e))


async def handle_create_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    """Create a new watchlist, optionally seeding it with symbols.

    Accepting an optional ``symbols[]`` lets a single confirmation create *and*
    populate the watchlist atomically, instead of forcing a separate
    ``Ask``-gated ``add_to_watchlist`` call per ticker (GH #19).
    """
    from sqlalchemy import func

    name = input.get("name", "").strip()
    if not name:
        return ToolResult(error="Watchlist name is required")

    # Normalize optional seed symbols: upper-case, drop blanks, dedupe (order-preserving).
    symbols: list[str] = []
    for raw in input.get("symbols") or []:
        sym = str(raw).strip().upper()
        if sym and sym not in symbols:
            symbols.append(sym)

    existing = (
        ctx.db.query(Watchlist)
        .filter(
            Watchlist.user_id == ctx.user_id,
            func.lower(Watchlist.name) == name.lower(),
        )
        .first()
    )
    before = watchlist_snapshot(existing) if existing is not None else None
    if existing:
        wl = existing
        status = "exists"
    else:
        # No watchlist-count cap: it lived only here (not the REST route), so an
        # Ask-gated create at the limit failed at execute time and the pending
        # action was silently marked ``rejected`` (GH #28).
        wl = Watchlist(name=name, user_id=ctx.user_id)
        ctx.db.add(wl)
        ctx.db.commit()
        ctx.db.refresh(wl)
        status = "created"

    output = {"id": wl.id, "name": wl.name, "status": status}
    added = []
    if symbols:
        present = {
            item.symbol
            for item in ctx.db.query(WatchlistItem)
            .filter(WatchlistItem.watchlist_id == wl.id)
            .all()
        }
        for sym in symbols:
            if sym in present:
                continue
            ctx.db.add(WatchlistItem(watchlist_id=wl.id, symbol=sym))
            added.append(sym)
        if added:
            ctx.db.commit()
        output["symbols_added"] = added

    if status != "created" and not added:
        return ToolResult(output=output)
    ctx.db.refresh(wl)
    patch = StatePatch(
        op=PatchOp.ADD if before is None else PatchOp.UPDATE,
        entity="watchlist",
        before=before,
        payload=watchlist_snapshot(wl),
    )
    return ToolResult(output=output, state_patch=patch)


async def handle_add_to_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    """Add a stock symbol to an existing watchlist."""
    watchlist_id = input.get("watchlist_id")
    symbol = input.get("symbol", "").upper()
    if not watchlist_id or not symbol:
        return ToolResult(error="watchlist_id and symbol are required")
    wl = (
        ctx.db.query(Watchlist)
        .filter(Watchlist.id == watchlist_id, Watchlist.user_id == ctx.user_id)
        .first()
    )
    if not wl:
        return ToolResult(error="Watchlist not found")
    existing = (
        ctx.db.query(WatchlistItem)
        .filter(
            WatchlistItem.watchlist_id == watchlist_id, WatchlistItem.symbol == symbol
        )
        .first()
    )
    if existing:
        return ToolResult(output={"message": f"{symbol} already in {wl.name}"})
    before = watchlist_snapshot(wl)
    item = WatchlistItem(watchlist_id=watchlist_id, symbol=symbol)
    ctx.db.add(item)
    ctx.db.commit()
    ctx.db.refresh(wl)
    patch = StatePatch(
        op=PatchOp.UPDATE,
        entity="watchlist",
        before=before,
        payload=watchlist_snapshot(wl),
    )
    return ToolResult(
        output={"message": f"Added {symbol} to {wl.name}"}, state_patch=patch
    )


async def handle_delete_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    """Delete a watchlist by ID (permanently removes the watchlist and all its items)."""
    watchlist_id = input.get("watchlist_id")
    if not watchlist_id:
        return ToolResult(error="watchlist_id is required")
    wl = (
        ctx.db.query(Watchlist)
        .filter(Watchlist.id == watchlist_id, Watchlist.user_id == ctx.user_id)
        .first()
    )
    if not wl:
        return ToolResult(error="Watchlist not found")
    before = watchlist_snapshot(wl)
    name = wl.name
    ctx.db.delete(wl)
    ctx.db.commit()
    patch = StatePatch(
        op=PatchOp.REMOVE,
        entity="watchlist",
        before=before,
        payload=None,
    )
    return ToolResult(
        output={"message": f"Deleted watchlist '{name}'"}, state_patch=patch
    )


async def handle_remove_from_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    """Remove a stock symbol from a watchlist."""
    watchlist_id = input.get("watchlist_id")
    symbol = input.get("symbol", "").upper()
    if not watchlist_id or not symbol:
        return ToolResult(error="watchlist_id and symbol are required")
    item = (
        ctx.db.query(WatchlistItem)
        .filter(
            WatchlistItem.watchlist_id == watchlist_id,
            WatchlistItem.symbol == symbol,
        )
        .join(Watchlist)
        .filter(Watchlist.user_id == ctx.user_id)
        .first()
    )
    if not item:
        return ToolResult(error=f"{symbol} not found in watchlist")
    wl = item.watchlist
    before = watchlist_snapshot(wl)
    ctx.db.delete(item)
    ctx.db.commit()
    ctx.db.refresh(wl)
    patch = StatePatch(
        op=PatchOp.UPDATE,
        entity="watchlist",
        before=before,
        payload=watchlist_snapshot(wl),
    )
    return ToolResult(output={"message": f"Removed {symbol}"}, state_patch=patch)


async def handle_watchlist_performance(input: dict, ctx: ToolContext) -> ToolResult:
    """Rank all watchlist stocks by multi-period returns with factor indicators."""
    watchlist_id = input.get("watchlist_id")

    if watchlist_id:
        wl = (
            ctx.db.query(Watchlist)
            .filter(Watchlist.id == watchlist_id, Watchlist.user_id == ctx.user_id)
            .first()
        )
        if not wl:
            return ToolResult(error="Watchlist not found")
        symbol_pairs = [(item.symbol, wl.name) for item in wl.items]
    else:
        wls = ctx.db.query(Watchlist).filter(Watchlist.user_id == ctx.user_id).all()
        symbol_pairs = [(item.symbol, wl.name) for wl in wls for item in wl.items]

    # deduplicate — keep first watchlist association
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for sym, wl_name in symbol_pairs:
        if sym not in seen:
            seen.add(sym)
            unique.append((sym, wl_name))

    if not unique:
        return ToolResult(error="No symbols found in watchlist(s)")

    rows = []
    for sym, wl_name in unique:
        perf = market_data.get_performance(sym).get("data") or {}
        tech = market_data.get_technicals(sym).get("data") or {}
        fund = market_data.get_fundamentals(sym).get("data") or {}
        rows.append(
            {
                "symbol": sym,
                "watchlist": wl_name,
                "name": fund.get("name"),
                "sector": fund.get("sector"),
                "one_day": perf.get("one_day_return"),
                "one_week": perf.get("one_week_return"),
                "one_month": perf.get("one_month_return"),
                "three_month": perf.get("three_month_return"),
                "ytd": perf.get("ytd_return"),
                "rsi_14": tech.get("rsi_14"),
                "dist_ma200": tech.get("dist_ma200"),
                "vol_30d": tech.get("vol_30d"),
            }
        )

    def _rank(key: str) -> list[dict]:
        return sorted(
            [r for r in rows if r.get(key) is not None],
            key=lambda r: r[key],
            reverse=True,
        )

    return ToolResult(
        output={
            "today": _rank("one_day"),
            "week": _rank("one_week"),
            "mtd": _rank("one_month"),
            "quarter": _rank("three_month"),
            "ytd": _rank("ytd"),
            "all_symbols": rows,
            "total_symbols": len(rows),
            "as_of": datetime.now(timezone.utc).isoformat(),
        }
    )


async def handle_undo_last_action(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.agent.undo import UndoError, undo_last_action

    try:
        output, patch = undo_last_action(
            ctx.db,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
        )
    except UndoError as error:
        return ToolResult(error=str(error))
    return ToolResult(output=output, state_patch=patch)


def _distinct_accounts(rows) -> list[dict]:
    """Collapse position rows into a distinct account list (first non-null type wins)."""
    seen: dict = {}
    for r in rows:
        if r.account_number not in seen:
            seen[r.account_number] = {
                "number": r.account_number,
                "name": r.account_name,
                "type": r.account_type,
            }
        elif r.account_type and not seen[r.account_number]["type"]:
            seen[r.account_number]["type"] = r.account_type
    return list(seen.values())


def _resolve_account_filter(input: dict, rows):
    """Apply fuzzy account filters to rows.

    Returns ``(filtered_rows, accounts, no_match_output)``. When account filters
    were supplied but matched nothing, ``no_match_output`` is a dict describing
    the available accounts (so the agent can ask); otherwise it is None.
    """
    accounts = _distinct_accounts(rows)
    acct_number = input.get("account_number")
    acct_name = input.get("account_name")
    acct_type = input.get("account_type")
    if not (acct_number or acct_name or acct_type):
        return rows, accounts, None

    res = resolve_accounts(
        accounts,
        account_number=acct_number,
        account_name=acct_name,
        account_type=acct_type,
    )
    if not res["matched"]:
        ref = acct_number or acct_name or acct_type
        return (
            [],
            accounts,
            {
                "message": f"No account matched '{ref}'.",
                "available_accounts": accounts,
            },
        )
    matched_numbers = {a["number"] for a in res["matched"]}
    return [r for r in rows if r.account_number in matched_numbers], accounts, None


def _positions_from_rows(rows) -> list[dict]:
    """Build per-position rows, attaching live quotes to tradeable holdings.

    Shared by ``handle_get_portfolio_positions`` and the merged
    ``handle_get_portfolio`` read — the live-quote math lives here once.
    """
    positions = []
    for r in rows:
        pos = {
            "account_number": r.account_number,
            "account_name": r.account_name,
            "account_type": r.account_type,
            "symbol": r.symbol,
            "description": r.description,
            "position_type": r.position_type,
            "quantity": r.quantity,
            "cost_basis_total": r.cost_basis_total,
            "avg_cost_basis": r.avg_cost_basis,
            "current_value": r.current_value,
        }
        # Try to get live quote for tradeable positions
        ptype = (r.position_type or "").lower()
        if (
            "cash" not in ptype
            and "money market" not in ptype
            and r.symbol
            and "**" not in r.symbol
        ):
            env = market_data.get_quote(r.symbol)
            if env["data"] is not None:
                live_price = env["data"].get("price", 0)
                qty = r.quantity or 0
                live_value = qty * live_price
                pos["live_price"] = live_price
                pos["live_value"] = live_value
                if r.cost_basis_total:
                    pos["total_gain_loss"] = live_value - r.cost_basis_total
                    pos["total_gain_loss_pct"] = (
                        (live_value - r.cost_basis_total) / r.cost_basis_total
                    ) * 100
            else:
                pos["live_price"] = None
        positions.append(pos)
    return positions


def _summary_from_rows(rows) -> dict:
    """Compute grand totals + per-account P&L from stored DB values (no live
    quotes). Shared by ``handle_get_portfolio_summary`` and the merged read.
    """
    by_account = {}
    for r in rows:
        acct = by_account.setdefault(
            r.account_number,
            {
                "account_name": r.account_name,
                "account_type": r.account_type,
                "total_value": 0,
                "cost_basis": 0,
                "day_gain_loss": 0,
                "positions": 0,
            },
        )
        acct["total_value"] += r.current_value or 0
        acct["cost_basis"] += r.cost_basis_total or 0
        acct["day_gain_loss"] += r.today_gain_loss_dollar or 0
        acct["positions"] += 1

    summary_accounts = []
    grand_value = 0
    grand_cost = 0
    grand_day = 0
    for num, acct in by_account.items():
        total_pnl = acct["total_value"] - acct["cost_basis"]
        total_pnl_pct = (
            (total_pnl / acct["cost_basis"] * 100) if acct["cost_basis"] else 0
        )
        summary_accounts.append(
            {
                "account_number": num,
                "account_name": acct["account_name"],
                "account_type": acct["account_type"],
                "total_value": round(acct["total_value"], 2),
                "total_pnl": round(total_pnl, 2),
                "total_pnl_pct": round(total_pnl_pct, 2),
                "day_gain_loss": round(acct["day_gain_loss"], 2),
                "positions_count": acct["positions"],
            }
        )
        grand_value += acct["total_value"]
        grand_cost += acct["cost_basis"]
        grand_day += acct["day_gain_loss"]

    grand_pnl = grand_value - grand_cost
    grand_pnl_pct = (grand_pnl / grand_cost * 100) if grand_cost else 0

    return {
        "total_value": round(grand_value, 2),
        "total_pnl": round(grand_pnl, 2),
        "total_pnl_pct": round(grand_pnl_pct, 2),
        "day_gain_loss": round(grand_day, 2),
        "accounts": summary_accounts,
    }


def _portfolio_rows(ctx: ToolContext):
    """Fetch all portfolio positions, ordered by account then symbol."""
    from app.models.portfolio_position import PortfolioPosition

    return (
        ctx.db.query(PortfolioPosition)
        .order_by(PortfolioPosition.account_number, PortfolioPosition.symbol)
        .all()
    )


_EMPTY_PORTFOLIO = {
    "positions": [],
    "message": "No portfolio positions found. Import a brokerage CSV first.",
}


async def handle_get_portfolio_positions(input: dict, ctx: ToolContext) -> ToolResult:
    """Return portfolio positions with live quotes (internal helper: the merged
    ``get_portfolio`` read is the registered surface — see #221)."""
    all_rows = _portfolio_rows(ctx)
    if not all_rows:
        return ToolResult(output=dict(_EMPTY_PORTFOLIO))

    rows, _accounts, no_match = _resolve_account_filter(input, all_rows)
    if no_match:
        return ToolResult(output=no_match)

    positions = _positions_from_rows(rows)
    data = {
        "accounts": _distinct_accounts(rows),
        "positions": positions,
        "count": len(positions),
    }
    return ToolResult(
        output=wrap_market_result(
            data=data,
            symbol="portfolio",
            source="yfinance",
            ttl_seconds=_QUOTE_TTL_SECONDS,
        )
    )


async def handle_get_portfolio_summary(input: dict, ctx: ToolContext) -> ToolResult:
    """Return portfolio summary with totals by account (internal helper: the
    merged ``get_portfolio`` read is the registered surface — see #221)."""
    all_rows = _portfolio_rows(ctx)
    if not all_rows:
        return ToolResult(
            output={
                "message": "No portfolio positions found. Import a brokerage CSV first."
            }
        )

    rows, _accounts, no_match = _resolve_account_filter(input, all_rows)
    if no_match:
        return ToolResult(output=no_match)

    return ToolResult(output=_summary_from_rows(rows))


async def handle_get_portfolio(input: dict, ctx: ToolContext) -> ToolResult:
    """Single portfolio read: live-quoted positions AND account summary in one
    wrapped payload (#221). Folds the two legacy reads — filters resolve once,
    the merged payload wraps once.
    """
    all_rows = _portfolio_rows(ctx)
    if not all_rows:
        return ToolResult(output=dict(_EMPTY_PORTFOLIO))

    rows, _accounts, no_match = _resolve_account_filter(input, all_rows)
    if no_match:
        return ToolResult(output=no_match)

    data = {
        "accounts": _distinct_accounts(rows),
        "positions": _positions_from_rows(rows),
        "summary": _summary_from_rows(rows),
    }
    return ToolResult(
        output=wrap_market_result(
            data=data,
            symbol="portfolio",
            source="yfinance",
            ttl_seconds=_QUOTE_TTL_SECONDS,
        )
    )


async def handle_skill(input: dict, ctx: ToolContext) -> ToolResult:
    """Load `~/.nirvana/skills/<slug>/SKILL.md` and return the body verbatim.

    The body IS the prompt — there is no execution sandbox. The agent reads
    it and follows the instructions using existing tools.
    """
    from app.lib.files import skills as skills_files
    from app.lib.files.base import SlugError

    slug = input.get("skill", "")
    if not slug:
        return ToolResult(error="Skill slug is required.")
    try:
        skill = skills_files.get_skill(slug)
    except SlugError as exc:
        return ToolResult(error=f"Invalid skill slug '{slug}': {exc}")
    if skill is None:
        return ToolResult(error=f"Skill '{slug}' not found.")
    return ToolResult(output=skill.body)


async def handle_web_search(input: dict, ctx: ToolContext) -> ToolResult:
    """Search the web using Exa API with highlights for token efficiency."""
    from app.config import settings

    api_key = settings.EXA_API_KEY
    if not api_key:
        return ToolResult(
            error="EXA_API_KEY not configured. Set it in ~/.nirvana/config.json or as an environment variable."
        )

    query = input.get("query", "").strip()
    if not query:
        return ToolResult(error="Query is required.")

    num_results = min(max(input.get("num_results", 5), 1), 10)
    category = input.get("category")
    include_domains = input.get("include_domains")

    try:
        from exa_py import Exa

        exa = Exa(api_key=api_key)

        kwargs = {
            "query": query,
            "num_results": num_results,
            "type": "auto",
            "contents": {"highlights": True},
        }
        if category:
            kwargs["category"] = category
        if include_domains:
            kwargs["include_domains"] = include_domains

        result = exa.search(**kwargs)

        results = []
        for r in result.results:
            item = {
                "title": r.title,
                "url": r.url,
                "published_date": r.published_date,
            }
            if hasattr(r, "highlights") and r.highlights:
                item["highlights"] = r.highlights
            results.append(item)

        return ToolResult(
            output={
                "query": query,
                "num_results": len(results),
                "results": results,
            }
        )
    except ImportError:
        return ToolResult(error="exa-py package not installed. Run: pip install exa-py")
    except Exception as e:
        logger.error(f"Exa search failed: {e}")
        return ToolResult(error=f"Web search failed: {e}")


def _validate_public_url(url: str) -> str | None:
    """Return an error string if *url* is not a safe public http(s) URL."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "web_fetch only supports http:// and https:// URLs."
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return "web_fetch cannot fetch localhost or local network addresses."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "web_fetch cannot fetch private or loopback IP addresses."
    except ValueError:
        pass
    return None


async def handle_web_fetch(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch clean full text from a public web URL (Exa contents -> HTTP fallback)."""
    import httpx

    from app.lib.providers.sec_edgar import _html_to_text

    url = str(input.get("url") or "").strip()
    if not url:
        return ToolResult(error="web_fetch requires a 'url'.")
    err = _validate_public_url(url)
    if err:
        return ToolResult(error=err)

    max_chars = max(1000, min(int(input.get("max_chars") or 30_000), 60_000))

    # Prefer Exa get_contents when configured (clean extraction on JS/IR sites).
    api_key = settings.EXA_API_KEY
    if api_key:
        try:
            from exa_py import Exa

            exa = Exa(api_key=api_key)
            resp = await asyncio.to_thread(exa.get_contents, [url], text=True)
            results = getattr(resp, "results", None) or []
            if results and getattr(results[0], "text", None):
                text = results[0].text.strip()
                return ToolResult(
                    output={
                        "url": url,
                        "title": getattr(results[0], "title", None) or "",
                        "source": "exa",
                        "total_chars": len(text),
                        "truncated": len(text) > max_chars,
                        "text": text[:max_chars],
                    }
                )
        except Exception as exc:
            logger.debug("Exa get_contents fallback to HTTP for %s: %s", url, exc)

    try:
        r = await asyncio.to_thread(
            httpx.get,
            url,
            headers={"User-Agent": "Nirvana/1.0 (investment research reader)"},
            timeout=15.0,
            follow_redirects=True,
        )
        r.raise_for_status()
        raw = r.text
        title_match = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
        title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else ""
        cleaned = _html_to_text(raw) if "<" in raw and ">" in raw else raw.strip()
        return ToolResult(
            output={
                "url": url,
                "title": title,
                "source": "http",
                "total_chars": len(cleaned),
                "truncated": len(cleaned) > max_chars,
                "text": cleaned[:max_chars],
            }
        )
    except Exception as exc:
        return ToolResult(error=f"web_fetch failed for {url}: {exc}")


# ---------------------------------------------------------------------------
# Artifact tools: research docs + composed views (user-space files)
# ---------------------------------------------------------------------------


async def handle_search_views(input: dict, ctx: ToolContext) -> ToolResult:
    """Search notes by ``query`` (substring over title/subjects/tags) plus
    optional ``subjects``/``tags`` membership filters (#222/#223).

    Delegates to ``views.search_views``, which scans the unified note store —
    including legacy ``research/*.md`` folded in by dual-read — so this one op
    covers the old ``get_research``/``get_view`` list surfaces. Returns
    ``summary()`` dicts (no blocks)."""
    from app.lib.files import views as views_lib

    notes = views_lib.search_views(
        str(input.get("query") or ""),
        subjects=input.get("subjects") or None,
        tags=input.get("tags") or None,
    )
    return ToolResult(output={"notes": notes})


async def _save_research_as_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Compose a research note (flat symbol/body/... params) onto the unified
    view schema and persist it as ``views/<slug>.json`` (#223).

    One note kind (D1): a research save is a view save composed via
    ``research_to_view`` — the same function dual-read uses (#222) — so a saved
    note is 1:1 with how a legacy ``.md`` would surface. No new ``.md`` is ever
    written; a same-slug legacy ``.md`` is superseded by ``save_view``.
    execute_python artifacts named in ``artifacts`` are pinned into the durable
    research asset store (issue #92) and carried into the view's manifest, served
    by slug at ``/api/artifacts/research/<slug>/<name>`` (unchanged route)."""
    from app.lib.files import research as research_lib
    from app.lib.files import views as views_lib
    from app.lib.files.base import FrontmatterError, SlugError

    try:
        symbol = str(input["symbol"]).strip().upper()
        slug = research_lib.symbol_to_slug(symbol)

        # Pin execute_python artifacts into durable research storage, recording
        # the surviving manifest (issue #92) — the one capability a plain compose
        # would drop. attach_assets writes under research/_assets/<slug>/, which
        # _supersede_legacy_note leaves intact and the artifact route resolves.
        artifacts: list[dict] = []
        names = input.get("artifacts") or []
        if names:
            from app.lib.agent.code_execution import (
                _render_hint_for,
                resolve_exec_artifact,
            )

            conv = getattr(ctx, "conversation_id", None)
            conv = str(conv) if conv is not None else "adhoc"
            sources = []
            for name in names:
                try:
                    src = resolve_exec_artifact(conv, str(name))
                except ValueError:
                    continue  # traversal attempt — skip
                if src is not None:
                    sources.append((src.name, src, _render_hint_for(src.name)))
            artifacts = research_lib.attach_assets(slug, sources)

        # research_to_view reads slug/symbol/name/conviction/tags/metrics/body/
        # artifacts only; last_updated/path/raw_frontmatter are placeholders.
        research = research_lib.Research(
            slug=slug,
            symbol=symbol,
            name=input.get("name"),
            conviction=input.get("conviction"),
            last_updated=None,
            tags=input.get("tags") or [],
            metrics=input.get("metrics") or [],
            body=input.get("body") or "",
            path=Path(f"{slug}.md"),
            raw_frontmatter={},
            artifacts=artifacts,
        )
        doc = views_lib.save_view(slug, views_lib.research_to_view(research))
        return ToolResult(
            output={
                "slug": doc.slug,
                "title": doc.title,
                "url": f"/views/{doc.slug}",
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except (FrontmatterError, SlugError) as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"workspace research save failed: {e}")
        return ToolResult(error=f"workspace research save failed: {e}")


async def handle_workspace_save(input: dict, ctx: ToolContext) -> ToolResult:
    """``workspace`` save dispatch. ``template="research"`` composes flat research
    params to a view (``_save_research_as_view``); otherwise a plain composed
    ``view`` dict is saved verbatim through ``handle_save_view`` unchanged —
    carrying its workflow-forward + persona-snapshot logic (#173)."""
    if input.get("template") == "research":
        return await _save_research_as_view(input, ctx)
    return await handle_save_view(input, ctx)


def _snapshot_workflow_persona(view: dict, ctx: ToolContext) -> None:
    """Fill unset ``workflow`` persona fields from the authoring conversation, so
    a later headless run reproduces the settings the view was composed under
    (issue #173). Snapshotting at save time makes the values explicit and
    survive conversation deletion. Explicit workflow values are never overwritten.
    """
    workflow = view.get("workflow") if isinstance(view, dict) else None
    if not isinstance(workflow, dict) or ctx.conversation_id is None:
        return
    from app.models.conversation import Conversation

    conv = (
        ctx.db.query(Conversation)
        .filter(Conversation.id == ctx.conversation_id)
        .first()
    )
    if conv is None:
        return
    for field in ("agent_slug", "model", "skill_slugs", "custom_instruction_slugs"):
        if not workflow.get(field) and getattr(conv, field):
            workflow[field] = getattr(conv, field)


async def handle_save_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Validate and save a composed dashboard view; renders at /views/{slug}."""
    from app.lib.files import views as views_lib
    from app.lib.files.base import FrontmatterError, SlugError

    try:
        view = input["view"]
        # A workflow run rewrites its own view in place via save_view, but the
        # agent (led by the runner prompt) rarely re-sends the 'workflow' block —
        # and save_view is a full replace, so the automation would be destroyed
        # on first run and the view would drop off /workflows. Carry an existing
        # workflow forward when the payload omits one; an explicit workflow (edit)
        # still wins.
        if isinstance(view, dict) and not view.get("workflow"):
            existing = views_lib.get_view(input["slug"])
            if existing is not None and existing.workflow:
                view["workflow"] = dict(existing.workflow)
        _snapshot_workflow_persona(view, ctx)
        doc = views_lib.save_view(input["slug"], view)
        return ToolResult(
            output={
                "slug": doc.slug,
                "title": doc.title,
                "url": f"/views/{doc.slug}",
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except (FrontmatterError, SlugError) as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"save_view failed: {e}")
        return ToolResult(error=f"save_view failed: {e}")


async def handle_get_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Read one view by slug, or list summaries when slug omitted."""
    from app.lib.files import views as views_lib

    slug = str(input.get("slug") or "").strip()
    if not slug:
        return ToolResult(
            output={"views": [v.summary() for v in views_lib.list_views()]}
        )
    doc = views_lib.get_view(slug)
    if doc is None:
        return ToolResult(output={"found": False, "slug": slug})
    return ToolResult(output=doc.to_dict())


# ---------------------------------------------------------------------------
# Persistent scripts (issue #91)
# ---------------------------------------------------------------------------


async def handle_save_script(input: dict, ctx: ToolContext) -> ToolResult:
    """Persist a reusable script; records the AST-derived tier (issue #91)."""
    from app.lib.agent import scripts
    from app.lib.files.base import SlugError

    try:
        m = scripts.save_script(
            input["slug"],
            input["code"],
            description=input.get("description", ""),
            params_schema=input.get("params_schema"),
            schedule=input.get("schedule"),
        )
        return ToolResult(
            output={
                "slug": m.slug,
                "tier": m.tier,
                "capabilities": m.capabilities,
                "schedule": m.schedule,
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except SlugError as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"save_script failed: {e}")
        return ToolResult(error=f"save_script failed: {e}")


async def handle_list_scripts(input: dict, ctx: ToolContext) -> ToolResult:
    """List saved scripts (manifest summaries, no source)."""
    from app.lib.agent import scripts

    return ToolResult(output={"scripts": [s.summary() for s in scripts.list_scripts()]})


async def handle_run_script(input: dict, ctx: ToolContext) -> ToolResult:
    """Re-run a saved script; mirrors execute_python's output shape (issue #91)."""
    from app.lib.agent import scripts

    try:
        result = scripts.run_script(input["slug"], params=input.get("params"))
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except FileNotFoundError as e:
        return ToolResult(error=str(e))

    return ToolResult(
        output={
            "slug": input["slug"],
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "stdout_truncated": result.stdout_truncated,
            "stderr_truncated": result.stderr_truncated,
            "artifacts": result.artifacts,
            "duration_ms": result.duration_ms,
        }
    )


# ---------------------------------------------------------------------------
# Briefing tools (issue #98) — the daily-briefing pipeline's SENSE/LOG seams
# ---------------------------------------------------------------------------

_MIN_EVIDENCE_CHARS = 20


async def handle_get_news_items(input: dict, ctx: ToolContext) -> ToolResult:
    """Staged news items within the lookback window, newest first.

    Optional ``symbol`` / ``holdings_only`` keep only items linked to that
    symbol / to the user's watchlist + portfolio symbols.
    """
    from datetime import timedelta

    from sqlalchemy import func

    from app.lib.briefing.news_match import holdings_universe
    from app.models.briefing import NewsItem, NewsSymbolLink

    lookback_hours = input.get("lookback_hours") or 36
    cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
    query = (
        ctx.db.query(NewsItem)
        .filter(NewsItem.published_missing.is_(False))
        .filter(func.coalesce(NewsItem.published_at, NewsItem.fetched_at) >= cutoff)
    )
    # Symbol filters ride the news_symbol_links join table (issue #183).
    symbols: set[str] | None = None
    if input.get("holdings_only"):
        symbols = holdings_universe(ctx.db, ctx.user_id)
    if input.get("symbol"):
        wanted = input["symbol"].strip().upper()
        symbols = {wanted} if symbols is None else symbols & {wanted}
    if symbols is not None:
        linked = ctx.db.query(NewsSymbolLink.news_item_id).filter(
            NewsSymbolLink.symbol.in_(symbols)
        )
        query = query.filter(NewsItem.id.in_(linked))
    rows = (
        query.order_by(func.coalesce(NewsItem.published_at, NewsItem.fetched_at).desc())
        .limit(200)
        .all()
    )
    return ToolResult(
        output={
            "lookback_hours": lookback_hours,
            "count": len(rows),
            "items": [
                {
                    "title": r.title,
                    "summary": r.summary,
                    "link": r.link,
                    "feed_name": r.feed_name,
                    "published_at": r.published_at.isoformat()
                    if r.published_at
                    else None,
                }
                for r in rows
            ],
        }
    )


async def handle_get_market_internals(input: dict, ctx: ToolContext) -> ToolResult:
    """Regime composite (schema A) — breadth over the user's watchlists (#181)."""
    from app.lib import market_internals

    return ToolResult(output=market_internals.regime_for_user(ctx.db, ctx.user_id))


async def handle_get_signal_history(input: dict, ctx: ToolContext) -> ToolResult:
    """Past signals for a subject — powers 'what happened last time this fired'."""
    from sqlalchemy import func

    from app.models.briefing import Signal

    subject = input["subject"].strip()
    limit = input.get("limit") or 5
    query = ctx.db.query(Signal).filter(
        Signal.user_id == ctx.user_id,
        func.upper(Signal.subject) == subject.upper(),
    )
    if input.get("signal_type"):
        query = query.filter(Signal.signal_type == input["signal_type"])
    rows = query.order_by(Signal.run_date.desc(), Signal.id.desc()).limit(limit).all()
    return ToolResult(
        output={
            "subject": subject,
            "signals": [
                {
                    "run_date": r.run_date.isoformat(),
                    "subject": r.subject,
                    "signal_type": r.signal_type,
                    "evidence": r.evidence,
                    "score": r.score,
                    "why_now": r.why_now,
                    "recommended_move": r.recommended_move,
                    "included_in_briefing": r.included_in_briefing,
                    "outcome_note": r.outcome_note,
                    "outcome_score": r.outcome_score,
                }
                for r in rows
            ],
        }
    )


async def handle_get_signal_convergence(input: dict, ctx: ToolContext) -> ToolResult:
    """Subjects where several independent signals stack up (schema D, #184)."""
    from app.lib.briefing.convergence import convergence

    window_days = input.get("window_days") or 14
    return ToolResult(
        output={
            "window_days": window_days,
            "clusters": convergence(ctx.db, ctx.user_id, window_days),
        }
    )


def _snippet(content: str, width: int = 160) -> str:
    """One-line snippet: collapse whitespace, truncate to `width` chars."""
    flat = " ".join((content or "").split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


async def handle_search_conversations(input: dict, ctx: ToolContext) -> ToolResult:
    """Cross-session recall over past conversations (issue #127).

    A lean grep primitive, agent-driven, zero LLM cost. Three modes:
    - ``around_message_id`` set -> scroll: a context window around that message.
    - ``query`` set -> search: flat matches (conversation id, message id, snippet).
    - neither -> browse: recent conversations, newest first.

    Dual-mode: SQLite uses the FTS5 ``messages_fts`` index; Postgres falls back
    to an ILIKE scan over the live messages table.
    """
    from sqlalchemy import func, text

    from app.models.conversation import Conversation
    from app.models.message import Message

    limit = max(1, min(int(input.get("limit") or 20), 100))
    offset = max(0, int(input.get("offset") or 0))

    # --- scroll mode ---------------------------------------------------------
    if input.get("around_message_id") is not None:
        anchor = (
            ctx.db.query(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(Message.id == input["around_message_id"])
            .filter(Conversation.user_id == ctx.user_id)
            .first()
        )
        if anchor is None:
            return ToolResult(
                error=f"Message {input['around_message_id']} not found",
                error_code="message_not_found",
            )
        window = max(1, min(int(input.get("window") or 3), 25))
        rows = (
            ctx.db.query(Message)
            .filter(Message.conversation_id == anchor.conversation_id)
            .order_by(Message.created_at, Message.id)
            .all()
        )
        idx = next(i for i, r in enumerate(rows) if r.id == anchor.id)
        around = rows[max(0, idx - window) : idx + window + 1]
        return ToolResult(
            output={
                "conversation_id": anchor.conversation_id,
                "messages": [
                    {"id": r.id, "role": r.role, "content": r.content} for r in around
                ],
            }
        )

    # --- browse mode ---------------------------------------------------------
    query = (input.get("query") or "").strip()
    if not query:
        rows = (
            ctx.db.query(
                Conversation.id,
                Conversation.title,
                Conversation.updated_at,
                func.count(Message.id).label("message_count"),
            )
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .filter(Conversation.user_id == ctx.user_id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return ToolResult(
            output={
                "conversations": [
                    {
                        "id": r.id,
                        "title": r.title,
                        "updated_at": r.updated_at.isoformat()
                        if r.updated_at
                        else None,
                        "message_count": r.message_count,
                    }
                    for r in rows
                ]
            }
        )

    # --- search mode ---------------------------------------------------------
    if settings.is_sqlite:
        # FTS5 MATCH, joined back to messages/conversations for the snippet and
        # ownership filter. Wrap the query as a phrase so user input can't be
        # read as FTS operator syntax.
        try:
            fts_rows = ctx.db.execute(
                text(
                    "SELECT m.id AS mid, m.conversation_id AS cid, m.role AS role, "
                    "m.content AS content, c.title AS title "
                    "FROM messages_fts f "
                    "JOIN messages m ON m.id = f.rowid "
                    "JOIN conversations c ON c.id = m.conversation_id "
                    "WHERE f.content MATCH :q AND c.user_id = :uid "
                    "ORDER BY m.id DESC LIMIT :lim OFFSET :off"
                ),
                {
                    "q": f'"{query}"',
                    "uid": ctx.user_id,
                    "lim": limit,
                    "off": offset,
                },
            ).all()
        except Exception as exc:  # FTS table absent / corrupt -> error state
            logger.warning("search_conversations FTS query failed: %s", exc)
            return ToolResult(
                error="Conversation search index is unavailable",
                error_code="fts_unavailable",
            )
        matches = [
            {
                "conversation_id": r.cid,
                "message_id": r.mid,
                "role": r.role,
                "snippet": _snippet(r.content),
                "conversation_title": r.title,
            }
            for r in fts_rows
        ]
    else:
        # ponytail: Postgres ILIKE scan, contract-sanctioned fallback. Swap for
        # a tsvector GIN index if search volume ever makes this scan hurt.
        rows = (
            ctx.db.query(Message, Conversation.title)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(Conversation.user_id == ctx.user_id)
            .filter(Message.content.ilike(f"%{query}%"))
            .order_by(Message.id.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        matches = [
            {
                "conversation_id": m.conversation_id,
                "message_id": m.id,
                "role": m.role,
                "snippet": _snippet(m.content),
                "conversation_title": title,
            }
            for m, title in rows
        ]

    return ToolResult(output={"matches": matches})


def _validate_signal(sig: dict) -> str | None:
    """Mechanical CHECK backstop — reject vague items. Returns a reason or None."""
    evidence = (sig.get("evidence") or "").strip()
    if len(evidence) < _MIN_EVIDENCE_CHARS:
        return f"evidence too vague (<{_MIN_EVIDENCE_CHARS} chars)"
    if not (sig.get("source_name") or "").strip():
        return "missing source_name"
    return None


async def handle_record_signals(input: dict, ctx: ToolContext) -> ToolResult:
    """Batch-insert today's scored signals, tied to the running BriefingRun."""
    from app.models.briefing import BriefingRun, Signal

    run = (
        ctx.db.query(BriefingRun)
        .filter(
            BriefingRun.user_id == ctx.user_id,
            BriefingRun.status == "running",
        )
        .order_by(BriefingRun.id.desc())
        .first()
    )
    if not run:
        return ToolResult(
            error="No running briefing run — record_signals only works inside a briefing run"
        )

    recorded = 0
    rejected: list[dict] = []
    for sig in input.get("signals", []):
        reason = _validate_signal(sig)
        if reason:
            rejected.append({"subject": sig.get("subject"), "reason": reason})
            continue
        published = sig.get("published_at")
        ctx.db.add(
            Signal(
                user_id=ctx.user_id,
                run_id=run.id,
                run_date=run.run_date,
                subject=sig["subject"].strip(),
                subject_type=sig.get("subject_type") or "symbol",
                signal_type=sig["signal_type"],
                evidence=sig["evidence"].strip(),
                source_name=sig.get("source_name"),
                source_url=sig.get("source_url"),
                published_at=datetime.fromisoformat(published)
                if isinstance(published, str)
                else None,
                confidence=sig.get("confidence"),
                score=sig.get("score"),
                why_now=sig.get("why_now"),
                recommended_move=sig.get("recommended_move"),
                included_in_briefing=bool(sig.get("included_in_briefing")),
            )
        )
        recorded += 1
    ctx.db.commit()
    return ToolResult(output={"recorded": recorded, "rejected": rejected})


# ---------------------------------------------------------------------------
# Registry builder
# ---------------------------------------------------------------------------


# Maps tool name -> frontend render hint for typed artifact rendering (Epic #18 P1).
# Tools not listed fall through to None (rendered as raw-JSON fallback). "metric" is
# reserved in the artifact vocabulary but emitted by no tool until the P2/P3 metric spine.
RENDER_HINTS = {
    # get_quote/get_price_history/query_market_data now render per-op inside the
    # `stocks` composite (quote_card/chart/table via dynamic_render_hint, #220).
    "get_portfolio": "table",
}

# Mutating-tool -> the frontend view resource(s) it invalidates. Single source
# of truth for the confirm-resume refresh contract (GH #22): the action_executed
# event carries these so pages subscribe by resource name without re-deriving it
# from the tool name. Tools absent here mutate no agent-visible view.
TOOL_AFFECTED_RESOURCES: dict[str, tuple[str, ...]] = {
    # The watchlist composite (create/add/remove/delete ops) confirms under
    # action_type="watchlist", so the refresh contract keys on the tool name.
    "watchlist": ("watchlists",),
    "undo_last_action": ("watchlists",),
    "create_monitor": ("alerts", "monitors"),
    "alerts": ("alerts", "monitors"),
    # A workspace save supersedes a same-slug legacy research/*.md, so BOTH the
    # views and research surfaces must refetch on confirm-resume (#223).
    "workspace": ("views", "research"),
}


def resources_for_tool(tool_name: str | None) -> list[str]:
    """Resources a tool mutates, as a list (empty for reads/unknown tools)."""
    return list(TOOL_AFFECTED_RESOURCES.get(tool_name or "", ()))


@dataclass
class Op:
    """One operation of a composite domain tool.

    ``activity_template`` is this op's activity string (interpolated with the
    tool_input like the tool-level one). ``required`` lists params the handler
    needs; a missing one yields a clear handler-validated error rather than a
    JSON-schema rejection, keeping the composite schema flat and cacheable.
    ``render_hint`` is this op's frontend artifact hint (e.g. quote_card / chart
    / table); it lets a heterogeneous domain keep per-op rendering under one tool.
    """

    handler: ToolHandler
    classification: ToolClassification
    activity_template: str | None = None
    required: tuple[str, ...] = ()
    render_hint: str | None = None


def register_domain(
    registry: ToolRegistry,
    *,
    name: str,
    description: str,
    params: dict[str, dict],
    operations: dict[str, Op],
    result_model: type[BaseModel] = UntypedToolResult,
    render_hint: str | None = None,
    affects_resources: tuple[str, ...] = (),
) -> None:
    """Register ONE composite ``Tool`` from a set of per-operation specs.

    Derives, in one place: the ``operation`` enum, the merged flat input schema
    (a required ``operation`` plus a superset of the shared ``params``), the
    dispatch handler (switch on ``operation`` -> the op's handler, with
    handler-validated required-param checks), a per-operation
    ``activity_template`` dict, and a ``dynamic_classification`` (op -> class,
    failing closed to WRITE on an unknown/missing operation).

    This one call is the whole extension path for a new domain (epic #217).
    """
    # Deterministic enum: sort so dict insertion order can't leak into the
    # emitted tool schema (prompt-cache invariant).
    op_names = sorted(operations)

    input_schema = {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": op_names,
                "description": "Which operation to perform.",
            },
            **params,
        },
        "required": ["operation"],
    }

    async def _dispatch(inp: dict, ctx: ToolContext) -> ToolResult:
        op_name = inp.get("operation")
        op = operations.get(op_name)
        if op is None:
            return ToolResult(
                error=(
                    f"Unknown operation '{op_name}' for {name}. "
                    f"Expected one of: {', '.join(op_names)}."
                )
            )
        missing = [p for p in op.required if not inp.get(p)]
        if missing:
            return ToolResult(
                error=(f"{name} operation '{op_name}' requires {', '.join(missing)}.")
            )
        return await op.handler(inp, ctx)

    def _classify(inp: dict) -> ToolClassification:
        op = operations.get(inp.get("operation"))
        # Fail closed: an unknown/missing op is treated as WRITE so it resolves
        # to Ask rather than silently auto-allowing.
        return op.classification if op is not None else ToolClassification.WRITE

    def _render(inp: dict) -> str | None:
        op = operations.get(inp.get("operation"))
        # Unknown/missing op -> no hint (raw-JSON fallback), never an error.
        return op.render_hint if op is not None else None

    # Only install the per-op hook when an op actually declares a hint; a domain
    # with uniform rendering (e.g. watchlist) keeps its static composite-level
    # render_hint instead of every op resolving to None.
    per_op_render = any(op.render_hint for op in operations.values())

    registry.register(
        Tool(
            name=name,
            description=description,
            input_schema=input_schema,
            result_model=result_model,
            classification=ToolClassification.WRITE,  # static fallback; hook decides
            handler=_dispatch,
            display_name=name.capitalize(),
            activity_template={
                op: spec.activity_template for op, spec in operations.items()
            },
            render_hint=render_hint,
            affects_resources=affects_resources,
            dynamic_classification=_classify,
            dynamic_render_hint=_render if per_op_render else None,
        )
    )


def resolve_activity_text(tool: Tool, tool_input: dict) -> str | None:
    """Resolve a tool's activity string for a given invocation.

    Handles both the single-string ``activity_template`` and the per-operation
    dict form used by composites (keyed by ``operation``). Missing interpolation
    keys fall back to the raw template, matching the legacy harness behavior.
    """
    template = tool.activity_template
    if isinstance(template, dict):
        template = template.get(tool_input.get("operation"))
    if not template:
        return None
    try:
        return template.format(**tool_input)
    except (KeyError, IndexError):
        return template


async def _handle_stocks_sql(input: dict, ctx: ToolContext) -> ToolResult:
    """Bridge the stocks ``sql`` op to ``handle_query_market_data``.

    The composite exposes a distinct ``sql`` param — kept separate from the
    ``search`` op's ``query`` so the model never conflates a ticker search with
    a SQL statement — but the legacy handler reads ``query``. Remap the key here
    and delegate to the handler unchanged; the SELECT-only write-block still runs
    inside it (#220).
    """
    return await handle_query_market_data({**input, "query": input.get("sql", "")}, ctx)


def build_builtin_registry() -> ToolRegistry:
    """Build and return a ToolRegistry with all builtin tools registered."""
    registry = ToolRegistry()

    # Import TOOL_DEFINITIONS for schemas
    from app.lib.agent.tools import TOOL_DEFINITIONS

    # Build a lookup of name -> definition for input_schema/description
    defs = {d["name"]: d for d in TOOL_DEFINITIONS}

    # (name, handler, classification, display_name, activity_template) tuples
    tool_specs = [
        (
            "get_user_memory",
            handle_get_user_memory,
            ToolClassification.READ,
            "User Memory",
            "Recalling your preferences",
        ),
        (
            "forget_fact",
            handle_forget_fact,
            ToolClassification.DESTRUCTIVE,
            "Forget Fact",
            "Forgetting fact {fact_id}",
        ),
        (
            "skill",
            handle_skill,
            ToolClassification.READ,
            "Skill",
            "Loading skill {skill}",
        ),
        (
            "heartbeat",
            handle_heartbeat,
            ToolClassification.WRITE,
            "Heartbeat",
            None,
        ),
        (
            "propose_action",
            handle_propose_action,
            ToolClassification.WRITE,
            "Propose Action",
            None,
        ),
        (
            "create_monitor",
            handle_create_monitor,
            ToolClassification.WRITE,
            "Create Monitor",
            "Setting up monitor for {symbol}",
        ),
        (
            "export_report",
            handle_export_report,
            ToolClassification.WRITE,
            "Export Report",
            "Exporting report: {title}",
        ),
        (
            "undo_last_action",
            handle_undo_last_action,
            ToolClassification.DESTRUCTIVE,
            "Undo Last Action",
            "Undoing the last agent mutation",
        ),
        (
            "get_portfolio",
            handle_get_portfolio,
            ToolClassification.READ,
            "Portfolio",
            "Loading portfolio",
        ),
        (
            "web_search",
            handle_web_search,
            ToolClassification.READ,
            "Web Search",
            "Searching the web for {query}",
        ),
        (
            "web_fetch",
            handle_web_fetch,
            ToolClassification.READ,
            "Web Fetch",
            "Reading {url}",
        ),
        (
            "save_script",
            handle_save_script,
            ToolClassification.WRITE,
            "Save Script",
            "Saving script: {slug}",
        ),
        (
            "list_scripts",
            handle_list_scripts,
            ToolClassification.READ,
            "List Scripts",
            None,
        ),
        (
            "delete_script",
            handle_delete_script,
            ToolClassification.DESTRUCTIVE,
            "Delete Script",
            "Deleting script {slug}",
        ),
        (
            "calendar",
            handle_calendar,
            ToolClassification.READ,
            "Market Calendar",
            "Checking market calendar",
        ),
        (
            "list_scheduled_jobs",
            handle_list_scheduled_jobs,
            ToolClassification.READ,
            "Scheduled Jobs",
            "Inspecting scheduled jobs",
        ),
        (
            "get_news_items",
            handle_get_news_items,
            ToolClassification.READ,
            "Get News",
            None,
        ),
        (
            "get_market_internals",
            handle_get_market_internals,
            ToolClassification.READ,
            "Market Internals",
            "Reading market internals",
        ),
        (
            "get_signal_history",
            handle_get_signal_history,
            ToolClassification.READ,
            "Signal History",
            None,
        ),
        (
            "get_signal_convergence",
            handle_get_signal_convergence,
            ToolClassification.READ,
            "Signal Convergence",
            None,
        ),
        (
            "search_conversations",
            handle_search_conversations,
            ToolClassification.READ,
            "Search Conversations",
            "Recalling past conversations",
        ),
        (
            "record_signals",
            handle_record_signals,
            ToolClassification.WRITE,
            "Record Signals",
            "Recording briefing signals",
        ),
    ]

    for name, handler, classification, display, template in tool_specs:
        defn = defs[name]
        dynamic_cls = None
        if name == "heartbeat":
            dynamic_cls = (
                lambda inp: ToolClassification.READ
                if inp.get("action") == "view"
                else ToolClassification.WRITE
            )
        registry.register(
            Tool(
                name=name,
                description=defn["description"],
                input_schema=defn["input_schema"],
                result_model=BUILTIN_RESULT_MODELS[name],
                classification=classification,
                handler=handler,
                display_name=display,
                activity_template=template,
                render_hint=RENDER_HINTS.get(name),
                affects_resources=TOOL_AFFECTED_RESOURCES.get(name, ()),
                dynamic_classification=dynamic_cls,
            )
        )

    # watchlist composite: one operation-dispatch tool folding the six legacy
    # per-op watchlist tools (epic #217 / #218). Each op routes to its original
    # handle_* function unchanged; dynamic_classification maps op -> class so
    # reads auto-allow and writes/destructive resolve to Ask.
    register_domain(
        registry,
        name="watchlist",
        result_model=BUILTIN_RESULT_MODELS["watchlist"],
        description=(
            "Manage the user's watchlists. Pass an `operation`:\n"
            "- `list`: the user's watchlists with IDs and item counts. Call "
            "first whenever the user references 'my watchlist' to map a name "
            "to a watchlist_id.\n"
            "- `items`: the stocks in one watchlist with live quotes "
            "(requires watchlist_id).\n"
            "- `performance`: rank all watchlist stocks by multi-period returns "
            "(today/week/MTD/quarter/YTD) with technicals and sector for factor "
            "analysis. Pass watchlist_id to scope to one list; omit for all. "
            "Use this when the user asks who outperformed, led, or topped a period.\n"
            "- `create`: a new watchlist by name; optionally seed it with "
            "symbols[] in one step.\n"
            "- `add`: add a symbol to an existing watchlist "
            "(requires watchlist_id, symbol).\n"
            "- `remove`: remove a symbol from a watchlist "
            "(requires watchlist_id, symbol).\n"
            "- `delete`: permanently delete a watchlist and its items "
            "(requires watchlist_id)."
        ),
        params={
            "watchlist_id": {
                "type": "integer",
                "description": "Target watchlist ID (items/add/remove/delete).",
            },
            "symbol": {
                "type": "string",
                "description": "Ticker symbol, e.g. AAPL (add/remove).",
            },
            "name": {
                "type": "string",
                "description": "Name for a new watchlist (create).",
            },
            "symbols": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional seed tickers for create, e.g. "
                "['AAPL', 'MSFT'].",
            },
        },
        operations={
            "list": Op(
                handle_get_watchlists,
                ToolClassification.READ,
                "Loading your watchlists",
            ),
            "items": Op(
                handle_get_watchlist_items,
                ToolClassification.READ,
                "Fetching watchlist stocks",
                required=("watchlist_id",),
            ),
            "create": Op(
                handle_create_watchlist,
                ToolClassification.WRITE,
                "Creating watchlist: {name}",
                required=("name",),
            ),
            "add": Op(
                handle_add_to_watchlist,
                ToolClassification.WRITE,
                "Adding {symbol} to watchlist",
                required=("watchlist_id", "symbol"),
            ),
            "remove": Op(
                handle_remove_from_watchlist,
                ToolClassification.WRITE,
                "Removing {symbol} from watchlist",
                required=("watchlist_id", "symbol"),
            ),
            "performance": Op(
                handle_watchlist_performance,
                ToolClassification.READ,
                "Ranking watchlist performance",
            ),
            "delete": Op(
                handle_delete_watchlist,
                ToolClassification.DESTRUCTIVE,
                "Deleting watchlist",
                required=("watchlist_id",),
            ),
        },
        render_hint="table",
        affects_resources=("watchlists",),
    )

    # stocks composite: the five single-symbol market-data tools folded into one
    # operation-dispatch tool (epic #217 / #220). Each op routes to its original
    # handle_* unchanged; all ops are READ so they auto-allow. Per-op render_hint
    # keeps quote_card/chart/table rendering under the single tool.
    register_domain(
        registry,
        name="stocks",
        result_model=BUILTIN_RESULT_MODELS["stocks"],
        description=(
            "Single-symbol market data and cache queries. Pass an `operation`:\n"
            "- `quote`: real-time price, change, volume, 200-day MA for one "
            "symbol (requires symbol). Upper-case the ticker; don't repeat it in "
            "one query.\n"
            "- `history`: closes for trend/charting (requires symbol). Default 6 "
            "months daily. For research pass `months` (up to 600) with "
            "`interval`='1mo' or '1wk' (daily is capped at 24 months) and "
            "`adjusted`=true for total return (dividends/splits).\n"
            "- `metrics`: composite per-stock performance (multi-period returns), "
            "technicals (vol, RSI-14, ATR%, dist MA-200, 52w), and valuation "
            "(P/E, mktcap, div yield) in one call (requires symbol). Pass "
            "`sections` to trim to a subset.\n"
            "- `fundamentals`: full company fundamentals — profile, valuation, "
            "margins, growth, balance sheet, and cash flow (requires symbol).\n"
            "- `earnings`: quarterly EPS/revenue earnings history (requires symbol).\n"
            "- `insider_trades`: SEC Form 4 insider transactions and 3-month net "
            "activity summary (requires symbol).\n"
            "- `search`: resolve a company name or partial ticker to symbols "
            "(requires query). Skip for well-known tickers.\n"
            "- `sql`: read-only SELECT/WITH/EXPLAIN over the DuckDB market cache "
            "(requires sql) — tables daily_prices, quotes_cache, fundamentals, "
            "stock_metrics, fred_observations (series_id, date, value — filled by "
            "`macro`). Prefer this for cross-symbol aggregations over repeated "
            "per-symbol calls."
        ),
        params={
            "symbol": {
                "type": "string",
                "description": "Ticker symbol, e.g. AAPL (quote/history/metrics/fundamentals/earnings/insider_trades).",
            },
            "symbols": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Batch ticker list (up to 15) for quote, history, or metrics in one call.",
            },
            "sections": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["performance", "technicals", "valuation"],
                },
                "description": "Optional subset of metrics sections; omit for all.",
            },
            "query": {
                "type": "string",
                "description": "Company name or partial ticker to search (search).",
            },
            "sql": {
                "type": "string",
                "description": "Read-only SELECT/WITH/EXPLAIN query over the cache (sql).",
            },
            "months": {
                "type": "integer",
                "description": "History span in months (history; default 6, max 600).",
            },
            "interval": {
                "type": "string",
                "enum": ["1d", "1wk", "1mo"],
                "description": "History bar size (history; default 1d).",
            },
            "adjusted": {
                "type": "boolean",
                "description": "Dividend/split-adjusted closes = total return (history).",
            },
        },
        operations={
            "quote": Op(
                handle_get_quote,
                ToolClassification.READ,
                "Fetching quote(s)",
                render_hint="quote_card",
            ),
            "history": Op(
                handle_get_price_history,
                ToolClassification.READ,
                "Loading price history",
                render_hint="chart",
            ),
            "metrics": Op(
                handle_get_stock_metrics,
                ToolClassification.READ,
                "Computing stock metrics",
            ),
            "fundamentals": Op(
                handle_get_fundamentals,
                ToolClassification.READ,
                "Fetching fundamentals for {symbol}",
                required=("symbol",),
            ),
            "earnings": Op(
                handle_get_earnings,
                ToolClassification.READ,
                "Fetching earnings history for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "insider_trades": Op(
                handle_get_insider_trades,
                ToolClassification.READ,
                "Fetching SEC Form 4 insider trades for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "search": Op(
                handle_search_symbol,
                ToolClassification.READ,
                "Searching for {query}",
                required=("query",),
            ),
            "sql": Op(
                _handle_stocks_sql,
                ToolClassification.READ,
                "Running market data query",
                required=("sql",),
                render_hint="table",
            ),
        },
    )

    # workspace composite: the four legacy note tools (save_research/get_research
    # /save_view/get_view) folded into one save/get/search tool over the unified
    # note store (epic #217 / #223). `save` with template="research" composes
    # flat research params to a view; a plain `save` writes a composed view
    # verbatim (handle_save_view, unchanged); `get`/`search` read the unified
    # surface, which dual-read folds legacy research/*.md into (#222). No Op-level
    # `required`: save's two shapes need different params, so every op is
    # handler-validated. affects_resources spans both caches — a save supersedes
    # a same-slug legacy .md.
    # macro: FRED economic/rates/credit series for factor and macro research
    # (#313). Observations also land in DuckDB fred_observations for SQL joins.
    register_domain(
        registry,
        name="macro",
        result_model=BUILTIN_RESULT_MODELS["macro"],
        description=(
            "FRED macro, rates, and credit time series (decades of history). "
            "Pass an `operation`:\n"
            "- `series`: observations for one FRED series (requires series_id; "
            "optional start/end YYYY-MM-DD, frequency d/w/m/q/a). Results are "
            "also stored in the `fred_observations` table for `stocks sql` joins.\n"
            "- `search`: find series ids by text (requires query).\n"
            "Useful ids: BAA, AAA (Moody's corporate yields, monthly since 1919), "
            "DGS10, DGS20, DGS30 (Treasury yields), BAA10Y (Baa minus 10y spread), "
            "BAMLC0A0CM / BAMLH0A0HYM2 (IG / HY OAS), "
            "BAMLCC0A0CMTRIV (IG corporate total-return index), T10Y2Y, CPIAUCSL, "
            "UNRATE, INDPRO. Prefer these long series over short ETF histories "
            "when testing a macro factor."
        ),
        params={
            "series_id": {
                "type": "string",
                "description": "FRED series id, e.g. BAA (series).",
            },
            "series_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Batch list of FRED series ids (up to 10) for one combined call (series).",
            },
            "start": {"type": "string", "description": "YYYY-MM-DD (series)."},
            "end": {"type": "string", "description": "YYYY-MM-DD (series)."},
            "frequency": {
                "type": "string",
                "enum": ["d", "w", "m", "q", "a"],
                "description": "Aggregate to this frequency (series).",
            },
            "query": {
                "type": "string",
                "description": "Text to search FRED for (search).",
            },
        },
        operations={
            "series": Op(
                handle_macro_series,
                ToolClassification.READ,
                "Fetching FRED macro series",
            ),
            "search": Op(
                handle_macro_search,
                ToolClassification.READ,
                "Searching FRED for {query}",
                required=("query",),
            ),
        },
    )

    register_domain(
        registry,
        name="filings",
        result_model=BUILTIN_RESULT_MODELS["filings"],
        description=(
            "Primary-source SEC EDGAR filings and XBRL financial statements "
            "(no API key required). Pass an `operation`:\n"
            "- `list`: recent SEC filings (10-K, 10-Q, 8-K, etc.) with filing "
            "dates, report dates, accession numbers, and archive URLs (requires symbol).\n"
            "- `facts`: standardized multi-year GAAP/XBRL financial history "
            "(revenue, gross_profit, operating_income, net_income, eps_diluted, "
            "operating_cash_flow, capex, free_cash_flow, cash, long_term_debt, "
            "shares_outstanding) with exact form & filing dates (requires symbol). "
            "Returns a tabular payload usable directly via `nirvana_data.result(\"rN\")`.\n"
            "- `read`: fetch and clean text from a filing by `accession_number` "
            "or latest `form` (default '10-K'), optionally sliced to a `section` "
            "(e.g. 'Item 1A' Risk Factors, 'Item 7' MD&A, 'Item 2' 10-Q MD&A). "
            "Large texts are stored under a handle for `read_result` / Python."
        ),
        params={
            "symbol": {
                "type": "string",
                "description": "US stock ticker symbol, e.g. AAPL.",
            },
            "forms": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Filing forms to include for `list`, e.g. ['10-K', '10-Q', '8-K'].",
            },
            "limit": {
                "type": "integer",
                "description": "Max filings to return for `list` (default 10, max 30).",
            },
            "metrics": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional subset of XBRL metrics for `facts`.",
            },
            "years": {
                "type": "integer",
                "description": "Lookback years for `facts` (default 5).",
            },
            "period": {
                "type": "string",
                "enum": ["annual", "quarterly", "both"],
                "description": "10-K only, 10-Q only, or both for `facts` (default 'both').",
            },
            "accession_number": {
                "type": "string",
                "description": "Specific SEC accession number for `read` (optional; defaults to latest `form`).",
            },
            "form": {
                "type": "string",
                "description": "Filing form for `read` when accession_number is omitted (default '10-K').",
            },
            "section": {
                "type": "string",
                "description": "Optional section heading to slice for `read`, e.g. 'Item 1A' or 'Item 7'.",
            },
            "max_chars": {
                "type": "integer",
                "description": "Maximum cleaned characters to return for `read` (default 40000).",
            },
        },
        operations={
            "list": Op(
                handle_filings_list,
                ToolClassification.READ,
                "Listing SEC filings for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "facts": Op(
                handle_filings_facts,
                ToolClassification.READ,
                "Fetching SEC XBRL financials for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "read": Op(
                handle_filings_read,
                ToolClassification.READ,
                "Reading SEC filing for {symbol}",
                required=("symbol",),
            ),
        },
    )

    register_domain(
        registry,
        name="workspace",
        result_model=BUILTIN_RESULT_MODELS["workspace"],
        description=(
            "Save, read, and search the user's research notes and dashboard "
            "views — one unified note store. Pass an `operation`:\n"
            '- `save`: create or overwrite a note. With `template:"research"`, '
            "pass flat fields (symbol required; optional body, name, conviction, "
            "tags, metrics, artifacts) and it composes a per-symbol research "
            "note. Without a template, pass `slug` + a composed `view` dict "
            "(typed blocks; data slots take static data or a live binding), "
            "saved verbatim. A view may carry an optional `workflow` to make it "
            "re-runnable: {prompt: str, schedule?: a typed object — either "
            "{type:'recurring', freq:'daily'|'weekly'|'monthly'|'quarterly'|"
            "'annual', time:'HH:MM' ET, day_of_week?, day_of_month?(1-28|'last'), "
            "month?} or {type:'event', on:'earnings', when:'same_day_evening'|"
            "'next_morning'}, model?, agent_slug?, skill_slugs?, "
            "custom_instruction_slugs?, tools?: {allow?, deny?}}; unset persona "
            "fields are snapshotted from the authoring conversation at save time. "
            "The prompt may use {{subject}} (first subject) and {{subjects}} "
            "(comma-joined) tokens filled from the view's subjects at run time. "
            "Add a workflow when the user wants recurring or event-triggered "
            "research on the view; load the 'view-authoring' skill for the full "
            "schema, binding sources, and schedule/token guidance before "
            "composing.\n"
            "- `get`: read one note by `slug`, or omit `slug` to list every "
            "note.\n"
            "- `search`: find notes by `query` (case-insensitive substring over "
            "title/subjects/tags), `subjects` (exact tickers), and/or `tags`. "
            "Omit all to list everything.\n"
            "- `run`: trigger an immediate headless workflow run for a view that "
            "has a `workflow` block (requires `slug`).\n"
            "- `delete`: permanently delete a view/note by `slug`."
        ),
        params={
            "slug": {
                "type": "string",
                "description": "Note slug — read one (get) or target a plain "
                "view save (save without a template).",
            },
            "view": {
                "type": "object",
                "description": "Composed view payload (typed blocks; optional "
                "`workflow`) for a plain save, saved verbatim. A persisted "
                "`workflow` drives scheduled/on-demand re-runs via "
                "POST /api/files/views/{slug}/run.",
            },
            "symbol": {
                "type": "string",
                "description": "Ticker for a research save, e.g. AAPL "
                '(save + template="research").',
            },
            "body": {
                "type": "string",
                "description": "Markdown thesis body (research save).",
            },
            "name": {
                "type": "string",
                "description": "Display title for a research note.",
            },
            "conviction": {
                "type": "string",
                "enum": ["high", "medium", "low", "none"],
                "description": "Conviction level (research save).",
            },
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Tags for a research note; also a search filter.",
            },
            "metrics": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Metric-grid items {label, value?|binding?, "
                "trend?} (research save).",
            },
            "artifacts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "execute_python filenames to pin into the note, "
                "e.g. ['chart.png'] (research save).",
            },
            "template": {
                "type": "string",
                "enum": ["research"],
                "description": 'Set to "research" to compose flat research fields '
                "into the note; omit for a verbatim view save.",
            },
            "query": {
                "type": "string",
                "description": "Search substring over title/subjects/tags (search).",
            },
            "subjects": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Filter search to notes covering these "
                "subjects/tickers (search).",
            },
        },
        operations={
            "save": Op(
                handle_workspace_save,
                ToolClassification.WRITE,
                "Saving to workspace",
            ),
            "get": Op(
                handle_get_view,
                ToolClassification.READ,
                "Loading workspace notes",
            ),
            "search": Op(
                handle_search_views,
                ToolClassification.READ,
                "Searching workspace notes",
            ),
            "run": Op(
                handle_workspace_run,
                ToolClassification.WRITE,
                "Running workflow for {slug}",
                required=("slug",),
            ),
            "delete": Op(
                handle_workspace_delete,
                ToolClassification.DESTRUCTIVE,
                "Deleting view {slug}",
                required=("slug",),
            ),
        },
        affects_resources=("views", "research"),
    )

    register_domain(
        registry,
        name="alerts",
        result_model=BUILTIN_RESULT_MODELS["alerts"],
        description=(
            "Full lifecycle management for investment monitors and alerts. "
            "Pass an `operation`:\n"
            "- `list`: list existing alerts (optional `symbol`, `status` filter).\n"
            "- `create`: create an alert (`symbol`, `condition_type`: "
            "'price_above' | 'price_below' | 'news_breaking', `params` or "
            "`threshold`, optional `repeat`, `message`, `on_trigger`: "
            "'notify' | 'investigate' | 'run_workflow', `on_trigger_prompt`, "
            "`on_trigger_view_slug`). Use `on_trigger='investigate'` when the "
            "user wants Nirvana to automatically investigate why an alert tripped.\n"
            "- `update`: edit `params`/`threshold`/`message`/`repeat`/`on_trigger` "
            "(requires `alert_id`).\n"
            "- `rearm`: re-arm a triggered or disabled alert (requires `alert_id`).\n"
            "- `disable`: pause an alert without deleting it (requires `alert_id`).\n"
            "- `delete`: permanently delete an alert (requires `alert_id`)."
        ),
        params={
            "alert_id": {
                "type": "integer",
                "description": "Target alert ID (update/rearm/disable/delete).",
            },
            "symbol": {
                "type": "string",
                "description": "Ticker symbol, e.g. NVDA (create/list filter).",
            },
            "condition_type": {
                "type": "string",
                "enum": ["price_above", "price_below", "news_breaking"],
                "description": "Alert condition evaluator (create).",
            },
            "params": {
                "type": "object",
                "description": "Condition params, e.g. {'threshold': 200} or {'sensitivity': 'critical-and-high'} (create/update).",
            },
            "threshold": {
                "type": "number",
                "description": "Shorthand price threshold for price_above/price_below.",
            },
            "repeat": {
                "type": "boolean",
                "description": "Re-arm automatically after cooldown instead of one-shot.",
            },
            "message": {
                "type": "string",
                "description": "Custom notification message.",
            },
            "status": {
                "type": "string",
                "enum": ["armed", "triggered", "disabled"],
                "description": "Optional status filter (list).",
            },
            "on_trigger": {
                "type": "string",
                "enum": ["notify", "investigate", "run_workflow"],
                "description": "Autonomous action on trigger: notify only, run an AI investigation, or refresh a workflow view.",
            },
            "on_trigger_prompt": {
                "type": "string",
                "description": "Optional custom focus prompt when on_trigger='investigate'.",
            },
            "on_trigger_view_slug": {
                "type": "string",
                "description": "Target view slug when on_trigger='run_workflow'.",
            },
        },
        operations={
            "list": Op(
                handle_alerts_list,
                ToolClassification.READ,
                "Listing active alerts",
            ),
            "create": Op(
                handle_alerts_create,
                ToolClassification.WRITE,
                "Creating {condition_type} alert for {symbol}",
                required=("symbol", "condition_type"),
            ),
            "update": Op(
                handle_alerts_update,
                ToolClassification.WRITE,
                "Updating alert #{alert_id}",
                required=("alert_id",),
            ),
            "rearm": Op(
                handle_alerts_rearm,
                ToolClassification.WRITE,
                "Re-arming alert #{alert_id}",
                required=("alert_id",),
            ),
            "disable": Op(
                handle_alerts_disable,
                ToolClassification.WRITE,
                "Disabling alert #{alert_id}",
                required=("alert_id",),
            ),
            "delete": Op(
                handle_alerts_delete,
                ToolClassification.DESTRUCTIVE,
                "Deleting alert #{alert_id}",
                required=("alert_id",),
            ),
        },
        affects_resources=("alerts", "monitors"),
    )

    # execute_python carries a per-invocation classification hook (Tier A auto-
    # runs, Tier B escalates to Ask), so it is registered outside the static-
    # classification loop above (GH #90).
    from app.lib.agent.code_execution import (
        classify_tool_input,
        handle_execute_python,
    )

    exec_defn = defs["execute_python"]
    registry.register(
        Tool(
            name="execute_python",
            description=exec_defn["description"],
            input_schema=exec_defn["input_schema"],
            result_model=BUILTIN_RESULT_MODELS["execute_python"],
            classification=ToolClassification.WRITE,
            handler=handle_execute_python,
            display_name="Run Python",
            activity_template="Running Python analysis",
            dynamic_classification=classify_tool_input,
        )
    )

    # run_script inherits the saved script's tier at call time (a script edited
    # to add a risky import re-escalates to Ask), so it too registers with a
    # per-invocation classification hook (GH #91).
    from app.lib.agent.scripts import classify_run_script_input

    run_defn = defs["run_script"]
    registry.register(
        Tool(
            name="run_script",
            description=run_defn["description"],
            input_schema=run_defn["input_schema"],
            result_model=BUILTIN_RESULT_MODELS["run_script"],
            classification=ToolClassification.WRITE,
            handler=handle_run_script,
            display_name="Run Script",
            activity_template="Running script: {slug}",
            dynamic_classification=classify_run_script_input,
        )
    )

    # remember_fact is a mutation (statically WRITE, so the mutation red-flag
    # check stays honest) but the contract is auto-allow: saving a fact the user
    # explicitly asked to remember should never nag with a confirmation. Every
    # write is still audited to StateLog. Same auto-allow mechanism as
    # execute_python's Tier A (dynamic hook → READ), so it registers with a hook
    # rather than in the static-classification loop (#128).
    remember_defn = defs["remember_fact"]
    registry.register(
        Tool(
            name="remember_fact",
            description=remember_defn["description"],
            input_schema=remember_defn["input_schema"],
            result_model=BUILTIN_RESULT_MODELS["remember_fact"],
            classification=ToolClassification.WRITE,
            handler=handle_remember_fact,
            display_name="Remember Fact",
            activity_template="Remembering: {content}",
            dynamic_classification=lambda _inp: ToolClassification.READ,
        )
    )

    add_model_defn = defs["add_model"]
    registry.register(
        Tool(
            name="add_model",
            description=add_model_defn["description"],
            input_schema=add_model_defn["input_schema"],
            result_model=BUILTIN_RESULT_MODELS["add_model"],
            classification=ToolClassification.WRITE,
            handler=handle_add_model,
            display_name="Add Model",
            activity_template="Adding model {id}",
        )
    )

    # delegate_task fans research out to isolated read-only subagents (#130). It
    # resolves its own child pool + LLM lazily at call time, so it needs no
    # injected deps here.
    # read_result: slice a stored tool result by handle (#328). Big results
    # reach the model as receipts; this is how it looks at rows when needed.
    from app.lib.agent import result_store

    registry.register(
        Tool(
            name="read_result",
            description=(
                "Look at rows of a stored tool result by its handle (e.g. r3). "
                "Large tool results are shown to you as a receipt (shape, span, "
                "stats) and kept in full on disk. Use this to inspect a slice "
                "(start/end dates, columns, limit). For calculations use "
                'nirvana_data.result("r3") inside execute_python instead.'
            ),
            input_schema=result_store.READ_RESULT_SCHEMA,
            result_model=BUILTIN_RESULT_MODELS["read_result"],
            classification=ToolClassification.READ,
            handler=result_store.handle_read_result,
            display_name="Read Result",
            activity_template="Reading stored result {handle}",
        )
    )

    from app.lib.agent.delegate_task import build_delegate_task_tool

    registry.register(build_delegate_task_tool())

    return registry

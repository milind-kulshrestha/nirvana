"""Watchlist, portfolio, and undo tool handlers."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

from app.lib import market_data
from app.lib.agent.builtin_tools.common import _QUOTE_TTL_SECONDS
from app.lib.agent.market_envelope import wrap_market_result
from app.lib.agent.state_patch import PatchOp, StatePatch
from app.lib.agent.tool_protocol import ToolContext, ToolResult
from app.lib.agent.undo import watchlist_snapshot
from app.lib.portfolio_match import resolve_accounts
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem

logger = logging.getLogger(__name__)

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

    def _fetch_row(pair: tuple[str, str]) -> dict:
        sym, wl_name = pair
        perf = market_data.get_performance(sym).get("data") or {}
        tech = market_data.get_technicals(sym).get("data") or {}
        fund = market_data.get_fundamentals(sym).get("data") or {}
        return {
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

    def _fetch_all() -> list[dict]:
        if len(unique) == 1:
            return [_fetch_row(unique[0])]
        workers = min(8, len(unique))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_fetch_row, unique))

    rows = await asyncio.to_thread(_fetch_all)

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


def _is_tradeable_position(row) -> bool:
    ptype = (row.position_type or "").lower()
    return (
        "cash" not in ptype
        and "money market" not in ptype
        and bool(row.symbol)
        and "**" not in row.symbol
    )


def _snapshot_rows(rows) -> list[SimpleNamespace]:
    """Copy ORM row fields into plain objects before offloading to a worker thread."""
    return [
        SimpleNamespace(
            account_number=r.account_number,
            account_name=r.account_name,
            account_type=r.account_type,
            symbol=r.symbol,
            description=r.description,
            position_type=r.position_type,
            quantity=r.quantity,
            cost_basis_total=r.cost_basis_total,
            avg_cost_basis=r.avg_cost_basis,
            current_value=r.current_value,
        )
        for r in rows
    ]


def _positions_from_rows(rows) -> list[dict]:
    """Build per-position rows, attaching live quotes to tradeable holdings.

    Shared by ``handle_get_portfolio_positions`` and the merged
    ``handle_get_portfolio`` read — the live-quote math lives here once.
    """
    tradeable_symbols = list(
        dict.fromkeys(r.symbol for r in rows if _is_tradeable_position(r))
    )
    quotes_by_symbol: dict[str, dict] = {}
    if len(tradeable_symbols) == 1:
        sym = tradeable_symbols[0]
        quotes_by_symbol[sym] = market_data.get_quote(sym)
    elif len(tradeable_symbols) > 1:
        workers = min(8, len(tradeable_symbols))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for sym, env in zip(
                tradeable_symbols, pool.map(market_data.get_quote, tradeable_symbols)
            ):
                quotes_by_symbol[sym] = env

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
        if _is_tradeable_position(r):
            env = quotes_by_symbol.get(r.symbol) or {"data": None}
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

    bt = sys.modules.get("app.lib.agent.builtin_tools")
    resolver = getattr(bt, "_resolve_account_filter", _resolve_account_filter)
    rows, _accounts, no_match = resolver(input, all_rows)
    if no_match:
        return ToolResult(output=no_match)

    accounts = _distinct_accounts(rows)
    positions = await asyncio.to_thread(_positions_from_rows, _snapshot_rows(rows))
    data = {
        "accounts": accounts,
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

    bt = sys.modules.get("app.lib.agent.builtin_tools")
    resolver = getattr(bt, "_resolve_account_filter", _resolve_account_filter)
    rows, _accounts, no_match = resolver(input, all_rows)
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

    bt = sys.modules.get("app.lib.agent.builtin_tools")
    resolver = getattr(bt, "_resolve_account_filter", _resolve_account_filter)
    rows, _accounts, no_match = resolver(input, all_rows)
    if no_match:
        return ToolResult(output=no_match)

    accounts = _distinct_accounts(rows)
    summary = _summary_from_rows(rows)
    positions = await asyncio.to_thread(_positions_from_rows, _snapshot_rows(rows))
    data = {
        "accounts": accounts,
        "positions": positions,
        "summary": summary,
    }
    return ToolResult(
        output=wrap_market_result(
            data=data,
            symbol="portfolio",
            source="yfinance",
            ttl_seconds=_QUOTE_TTL_SECONDS,
        )
    )

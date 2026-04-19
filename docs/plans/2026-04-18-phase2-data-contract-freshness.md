# Phase 2: Data Contract & Freshness — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Every market-data tool returns a canonical envelope with freshness metadata (`as_of`, `source`, `ttl_seconds`, `is_stale`), and the agent reasons over staleness before recommending mutations.

**Architecture:** A `MarketEnvelope` dataclass wraps every market-tool result with a `MarketMeta` sidecar. Cache-layer helpers expose `fetched_at` timestamps so handlers can compute `is_stale = age > ttl`. The envelope is applied at the tool-handler level (`builtin_tools.py`), keeping the low-level `openbb.py` functions unchanged. The system prompt gains a staleness rule.

**Tech Stack:** Python 3.11, dataclasses, DuckDB (market_cache), pytest + pytest-asyncio

**Test runner:** `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest` (run from `backend/` directory)

---

## Task 1: MarketEnvelope Dataclass + Builder

**Files:**
- Create: `backend/app/lib/agent/market_envelope.py`
- Test: `backend/tests/test_market_envelope.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_market_envelope.py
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
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lib.agent.market_envelope'`

**Step 3: Write minimal implementation**

```python
# backend/app/lib/agent/market_envelope.py
"""Canonical market data envelope (F-C2 / IP6 / IP9).

Every market-data tool wraps its result in this envelope so the agent
can reason over data freshness before recommending mutations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class MarketMeta:
    """Freshness metadata for a market data result."""
    symbol: str
    as_of: datetime
    source: str
    ttl_seconds: int
    is_stale: bool


def wrap_market_result(
    data: Any,
    *,
    symbol: str,
    source: str,
    ttl_seconds: int,
    fetched_at: datetime | None = None,
) -> dict:
    """Wrap a market data result in the canonical envelope.

    Args:
        data: The raw market data (dict or list).
        symbol: Ticker symbol.
        source: Data source (e.g. "fmp", "openbb", "cache").
        ttl_seconds: Expected time-to-live in seconds.
        fetched_at: When the data was fetched (UTC). Defaults to now.

    Returns:
        ``{"data": ..., "meta": {"symbol", "as_of", "source", "ttl_seconds", "is_stale"}}``
    """
    now = datetime.now(timezone.utc)
    if fetched_at is None:
        fetched_at = now

    age_seconds = (now - fetched_at).total_seconds()
    is_stale = age_seconds > ttl_seconds

    return {
        "data": data,
        "meta": {
            "symbol": symbol,
            "as_of": fetched_at.isoformat(),
            "source": source,
            "ttl_seconds": ttl_seconds,
            "is_stale": is_stale,
        },
    }
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/market_envelope.py backend/tests/test_market_envelope.py
git commit -m "feat(agent): add MarketEnvelope data contract for freshness metadata (IP6)"
```

---

## Task 2: Cache Metadata Helpers

**Files:**
- Modify: `backend/app/lib/market_cache.py:114-168` — add `get_quote_fetched_at()` and `get_fundamentals_fetched_at()`
- Test: `backend/tests/test_cache_metadata.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_cache_metadata.py
"""Tests for cache metadata helpers (fetched_at timestamps)."""
import json
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock


class TestGetQuoteFetchedAt:
    def test_returns_timestamp_for_cached_quote(self):
        from app.lib.market_cache import cache_quote, get_quote_fetched_at
        cache_quote("TEST_META", {"price": 100})
        result = get_quote_fetched_at("TEST_META")
        assert result is not None
        assert isinstance(result, datetime)
        assert result.tzinfo is not None  # must be timezone-aware

    def test_returns_none_for_missing_quote(self):
        from app.lib.market_cache import get_quote_fetched_at
        result = get_quote_fetched_at("NONEXISTENT_XYZ_999")
        assert result is None

    def test_returns_timestamp_regardless_of_ttl(self):
        """fetched_at should be returned even if the quote is expired."""
        from app.lib.market_cache import get_quote_fetched_at, _get_connection
        conn = _get_connection()
        # Insert a quote with old timestamp
        old_time = datetime(2020, 1, 1, tzinfo=timezone.utc)
        conn.execute(
            "INSERT OR REPLACE INTO quotes_cache (symbol, data, fetched_at) VALUES (?, ?::JSON, ?)",
            ["OLD_META_TEST", json.dumps({"price": 50}), old_time],
        )
        result = get_quote_fetched_at("OLD_META_TEST")
        assert result is not None
        # Should be the old timestamp, not filtered by TTL
        assert result.year == 2020


class TestGetFundamentalsFetchedAt:
    def test_returns_timestamp_for_cached_fundamentals(self):
        from app.lib.market_cache import cache_fundamentals, get_fundamentals_fetched_at
        cache_fundamentals("TEST_FUND_META", {"pe_ratio": 25})
        result = get_fundamentals_fetched_at("TEST_FUND_META")
        assert result is not None
        assert isinstance(result, datetime)

    def test_returns_none_for_missing_fundamentals(self):
        from app.lib.market_cache import get_fundamentals_fetched_at
        result = get_fundamentals_fetched_at("NONEXISTENT_FUND_999")
        assert result is None
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_cache_metadata.py -v`
Expected: FAIL — `ImportError: cannot import name 'get_quote_fetched_at'`

**Step 3: Add metadata helpers to market_cache.py**

Add after the `cache_quote` function (after line 167):

```python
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
```

Add after the `cache_fundamentals` function (after line 270):

```python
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
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_cache_metadata.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/market_cache.py backend/tests/test_cache_metadata.py
git commit -m "feat(cache): add fetched_at metadata helpers for MarketEnvelope (IP9)"
```

---

## Task 3: Wrap get_quote Tool Handler

**Files:**
- Modify: `backend/app/lib/agent/builtin_tools.py:37-45` — wrap `handle_get_quote` result in envelope
- Test: `backend/tests/test_market_envelope_integration.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_market_envelope_integration.py
"""Integration tests for market tool envelope wrapping (F-C2)."""
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

from app.lib.agent.builtin_tools import handle_get_quote
from app.lib.agent.tool_protocol import ToolContext


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


class TestGetQuoteEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope_with_meta(self, ctx):
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote, \
             patch("app.lib.agent.builtin_tools.get_ma_200") as mock_ma:
            mock_quote.return_value = {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}
            mock_ma.return_value = 145.0

            with patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=datetime.now(timezone.utc)):
                result = await handle_get_quote({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["data"]["price"] == 150.0
        assert output["data"]["ma_200"] == 145.0
        assert output["meta"]["symbol"] == "AAPL"
        assert output["meta"]["source"] == "fmp"
        assert output["meta"]["ttl_seconds"] == 900
        assert output["meta"]["is_stale"] is False

    @pytest.mark.asyncio
    async def test_stale_quote_flagged(self, ctx):
        old_time = datetime.now(timezone.utc) - timedelta(minutes=20)
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote, \
             patch("app.lib.agent.builtin_tools.get_ma_200") as mock_ma:
            mock_quote.return_value = {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}
            mock_ma.return_value = 145.0

            with patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=old_time):
                result = await handle_get_quote({"symbol": "AAPL"}, ctx)

        assert result.output["meta"]["is_stale"] is True

    @pytest.mark.asyncio
    async def test_error_not_wrapped(self, ctx):
        """Errors should NOT be wrapped in an envelope."""
        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote:
            mock_quote.side_effect = Exception("API down")
            from app.lib.openbb import SymbolNotFoundError
            mock_quote.side_effect = SymbolNotFoundError("FAKE not found")

            result = await handle_get_quote({"symbol": "FAKE"}, ctx)

        assert result.is_error
        assert "meta" not in (result.output or {})
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope_integration.py -v`
Expected: FAIL — no `_get_market_fetched_at` function, no `data`/`meta` keys in output

**Step 3: Add helper and update handle_get_quote**

In `backend/app/lib/agent/builtin_tools.py`, add import at top (after line 12):

```python
from app.lib.agent.market_envelope import wrap_market_result
```

Add helper function after the `_get_readonly_connection` function (after line 31):

```python
# TTL constants matching market_cache.py
_QUOTE_TTL_SECONDS = 900       # 15 minutes
_FUNDAMENTALS_TTL_SECONDS = 86400  # 24 hours


def _get_market_fetched_at(symbol: str, cache_type: str = "quote") -> datetime | None:
    """Look up when market data was last fetched from cache."""
    try:
        if cache_type == "quote":
            from app.lib.market_cache import get_quote_fetched_at
            return get_quote_fetched_at(symbol)
        else:
            from app.lib.market_cache import get_fundamentals_fetched_at
            return get_fundamentals_fetched_at(symbol)
    except Exception:
        return None
```

Replace the `handle_get_quote` function (lines 37-45):

```python
async def handle_get_quote(input: dict, ctx: ToolContext) -> ToolResult:
    """Get real-time quote with 200-day moving average."""
    symbol = input["symbol"].upper()
    try:
        quote = get_quote(symbol)
        ma200 = get_ma_200(symbol)
        data = {**quote, "symbol": symbol, "ma_200": ma200}
        fetched_at = _get_market_fetched_at(symbol, "quote")
        return ToolResult(output=wrap_market_result(
            data=data,
            symbol=symbol,
            source="fmp",
            ttl_seconds=_QUOTE_TTL_SECONDS,
            fetched_at=fetched_at,
        ))
    except (SymbolNotFoundError, OpenBBTimeoutError) as e:
        return ToolResult(error=str(e))
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope_integration.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/builtin_tools.py backend/tests/test_market_envelope_integration.py
git commit -m "feat(agent): wrap get_quote in MarketEnvelope with freshness metadata (F-C2)"
```

---

## Task 4: Wrap Remaining Market Tool Handlers

**Files:**
- Modify: `backend/app/lib/agent/builtin_tools.py` — wrap `handle_get_price_history`, `handle_get_watchlist_items`, `handle_get_portfolio_positions`, `handle_get_etf_snapshot`, `handle_get_etf_holdings`
- Test: `backend/tests/test_market_envelope_integration.py` — add tests for each handler

**Step 1: Write the failing tests**

Append to `backend/tests/test_market_envelope_integration.py`:

```python
from app.lib.agent.builtin_tools import (
    handle_get_price_history,
    handle_get_watchlist_items,
    handle_get_portfolio_positions,
    handle_get_etf_snapshot,
    handle_get_etf_holdings,
)


class TestGetPriceHistoryEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        with patch("app.lib.agent.builtin_tools.get_history") as mock_hist:
            mock_hist.return_value = [
                {"date": "2026-01-01", "close": 150.0},
                {"date": "2026-01-02", "close": 151.0},
            ]
            result = await handle_get_price_history({"symbol": "AAPL"}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["symbol"] == "AAPL"
        assert len(output["data"]["data"]) == 2


class TestGetWatchlistItemsEnvelope:
    @pytest.mark.asyncio
    async def test_items_include_meta(self, ctx):
        """Each item in the list should have the envelope structure."""
        mock_wl = MagicMock()
        mock_wl.items = [MagicMock(symbol="AAPL"), MagicMock(symbol="MSFT")]

        ctx.db.query.return_value.filter.return_value.first.return_value = mock_wl

        with patch("app.lib.agent.builtin_tools.get_quote") as mock_quote:
            mock_quote.return_value = {"price": 150.0, "change": 1.0, "change_percent": 0.5, "volume": 100}
            with patch("app.lib.agent.builtin_tools._get_market_fetched_at", return_value=datetime.now(timezone.utc)):
                result = await handle_get_watchlist_items({"watchlist_id": 1}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert len(output["data"]) == 2
        assert output["meta"]["symbol"] == "watchlist"


class TestGetEtfSnapshotEnvelope:
    @pytest.mark.asyncio
    async def test_returns_envelope(self, ctx):
        with patch("app.lib.agent.builtin_tools.get_etf_snapshot") as mock_snap:
            mock_snap.return_value = {"groups": {}, "built_at": "2026-04-18T12:00:00"}
            result = await handle_get_etf_snapshot({}, ctx)

        assert not result.is_error
        output = result.output
        assert "data" in output
        assert "meta" in output
        assert output["meta"]["source"] == "cache"
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope_integration.py -v`
Expected: FAIL — handlers still return raw data without envelope

**Step 3: Update remaining handlers**

In `backend/app/lib/agent/builtin_tools.py`, replace each handler:

**handle_get_price_history** (lines 90-96):

```python
async def handle_get_price_history(input: dict, ctx: ToolContext) -> ToolResult:
    """Get 6-month price history for charting."""
    symbol = input["symbol"].upper()
    try:
        history = get_history(symbol)
        data = {"symbol": symbol, "data": history, "count": len(history)}
        fetched_at = _get_market_fetched_at(symbol, "quote")
        return ToolResult(output=wrap_market_result(
            data=data,
            symbol=symbol,
            source="fmp",
            ttl_seconds=_FUNDAMENTALS_TTL_SECONDS,  # history is long-lived
            fetched_at=fetched_at,
        ))
    except (SymbolNotFoundError, OpenBBTimeoutError) as e:
        return ToolResult(error=str(e))
```

**handle_get_watchlist_items** (lines 66-87):

```python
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
        try:
            quote = get_quote(item.symbol)
            items.append({"symbol": item.symbol, **quote})
        except Exception:
            items.append({"symbol": item.symbol, "error": "Failed to fetch quote"})

    return ToolResult(output=wrap_market_result(
        data=items,
        symbol="watchlist",
        source="fmp",
        ttl_seconds=_QUOTE_TTL_SECONDS,
    ))
```

**handle_get_etf_snapshot** (lines 370-378):

```python
async def handle_get_etf_snapshot(input: dict, ctx: ToolContext) -> ToolResult:
    """Return cached ETF snapshot."""
    try:
        from app.lib.market_cache import get_etf_snapshot
        snapshot = get_etf_snapshot()
        if snapshot is None:
            return ToolResult(output={"groups": {}, "built_at": None, "message": "No ETF snapshot available yet"})
        return ToolResult(output=wrap_market_result(
            data=snapshot,
            symbol="etf_dashboard",
            source="cache",
            ttl_seconds=_QUOTE_TTL_SECONDS,
        ))
    except Exception as e:
        return ToolResult(error=str(e))
```

**handle_get_etf_holdings** (lines 382-401):

```python
async def handle_get_etf_holdings(input: dict, ctx: ToolContext) -> ToolResult:
    """Return ETF top holdings (cached 24h, lazy-fetched on miss)."""
    symbol = input.get("symbol", "").upper()
    if not symbol:
        return ToolResult(error="symbol is required")
    try:
        from app.lib.market_cache import get_etf_holdings, save_etf_holdings
        from app.lib.etf_engine import fetch_etf_holdings_sync
        import asyncio

        cached = get_etf_holdings(symbol)
        if cached is not None:
            return ToolResult(output=wrap_market_result(
                data=cached,
                symbol=symbol,
                source="cache",
                ttl_seconds=_FUNDAMENTALS_TTL_SECONDS,
            ))

        data = await asyncio.to_thread(fetch_etf_holdings_sync, symbol)
        if data:
            save_etf_holdings(symbol, data)
        return ToolResult(output=wrap_market_result(
            data=data or {"message": f"No holdings data for {symbol}"},
            symbol=symbol,
            source="fmp",
            ttl_seconds=_FUNDAMENTALS_TTL_SECONDS,
        ))
    except Exception as e:
        return ToolResult(error=str(e))
```

**handle_get_portfolio_positions** (lines 432-480):

```python
async def handle_get_portfolio_positions(input: dict, ctx: ToolContext) -> ToolResult:
    """Return portfolio positions with live quotes."""
    from app.models.portfolio_position import PortfolioPosition

    query = ctx.db.query(PortfolioPosition)
    account_number = input.get("account_number")
    if account_number:
        query = query.filter(PortfolioPosition.account_number == account_number)
    rows = query.order_by(PortfolioPosition.account_number, PortfolioPosition.symbol).all()

    if not rows:
        return ToolResult(output={"positions": [], "message": "No portfolio positions found. Import a brokerage CSV first."})

    positions = []
    for r in rows:
        pos = {
            "account_number": r.account_number,
            "account_name": r.account_name,
            "symbol": r.symbol,
            "description": r.description,
            "position_type": r.position_type,
            "quantity": r.quantity,
            "cost_basis_total": r.cost_basis_total,
            "avg_cost_basis": r.avg_cost_basis,
            "current_value": r.current_value,
        }
        ptype = (r.position_type or "").lower()
        if "cash" not in ptype and "money market" not in ptype and r.symbol and "**" not in r.symbol:
            try:
                quote = get_quote(r.symbol)
                live_price = quote.get("price", 0)
                qty = r.quantity or 0
                live_value = qty * live_price
                pos["live_price"] = live_price
                pos["live_value"] = live_value
                if r.cost_basis_total:
                    pos["total_gain_loss"] = live_value - r.cost_basis_total
                    pos["total_gain_loss_pct"] = ((live_value - r.cost_basis_total) / r.cost_basis_total) * 100
            except Exception:
                pos["live_price"] = None
        positions.append(pos)

    accounts = list({r.account_number: r.account_name for r in rows}.items())
    data = {
        "accounts": [{"number": n, "name": nm} for n, nm in accounts],
        "positions": positions,
        "count": len(positions),
    }
    return ToolResult(output=wrap_market_result(
        data=data,
        symbol="portfolio",
        source="fmp",
        ttl_seconds=_QUOTE_TTL_SECONDS,
    ))
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_market_envelope_integration.py -v`
Expected: all PASS

**Step 5: Run existing builtin_tools tests to check for regressions**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_builtin_tools.py -v`
Expected: all PASS (existing tests may need updates if they assert on raw output structure — fix any breakage by updating assertions to expect `output["data"]` instead of `output` directly)

**Step 6: Commit**

```bash
git add backend/app/lib/agent/builtin_tools.py backend/tests/test_market_envelope_integration.py
git commit -m "feat(agent): wrap remaining market tools in MarketEnvelope (F-C2)"
```

---

## Task 5: System Prompt Staleness Rule

**Files:**
- Modify: `backend/app/lib/agent/prompts.py:195-245` — add staleness reasoning rule
- Test: `backend/tests/test_prompts_staleness.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_prompts_staleness.py
"""Tests for staleness rule in system prompt."""
from app.lib.agent.prompts import build_system_prompt


class TestStalenessRule:
    def test_system_prompt_contains_staleness_rule(self):
        prompt = build_system_prompt()
        assert "is_stale" in prompt
        assert "meta" in prompt.lower()

    def test_staleness_rule_mentions_confirmation(self):
        """Prompt should instruct agent to confirm with user before acting on stale data."""
        prompt = build_system_prompt()
        # Should mention needing confirmation when data is stale
        assert "stale" in prompt.lower()
        assert "confirm" in prompt.lower() or "warn" in prompt.lower()
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_prompts_staleness.py -v`
Expected: FAIL — `is_stale` not in prompt

**Step 3: Add staleness rule to system prompt**

In `backend/app/lib/agent/prompts.py`, add a new section to the system prompt string (inside `build_system_prompt`, before the `## Guidelines` section at line 239). Insert after the `## Component Context` section:

```python

## Data Freshness

Market data tools return results wrapped in an envelope:
```json
{{"data": {{...}}, "meta": {{"symbol": "AAPL", "as_of": "...", "source": "fmp", "ttl_seconds": 900, "is_stale": false}}}}
```

- Always check `meta.is_stale` before reasoning about market data.
- When `meta.is_stale` is `true`, warn the user that the data may be outdated and confirm before recommending any portfolio action or mutation.
- Reference `meta.as_of` when citing prices so the user knows the data timestamp.
- Do not make investment-related recommendations based on stale data without explicit user acknowledgment.
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_prompts_staleness.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/prompts.py backend/tests/test_prompts_staleness.py
git commit -m "feat(agent): add data freshness staleness rule to system prompt (F-C2)"
```

---

## Task 6: Fix Test Regressions + Full Suite

**Files:**
- Modify: `backend/tests/test_builtin_tools.py` — update any assertions broken by envelope wrapping
- No new files

**Step 1: Run full test suite**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v`

Identify any failures caused by the envelope change (tests that assert `result.output["price"]` instead of `result.output["data"]["price"]`, etc.).

**Step 2: Fix broken assertions**

For each failing test, update the assertion to unwrap the envelope. The pattern is:

Before: `assert result.output["price"] == 150.0`
After: `assert result.output["data"]["price"] == 150.0`

Only update tests for handlers that now return envelopes. Non-market tools (watchlist CRUD, memory, etc.) should be unchanged.

**Step 3: Run full suite again**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v`
Expected: all PASS

**Step 4: Commit**

```bash
git add backend/tests/
git commit -m "test: fix assertions for MarketEnvelope output structure"
```

---

## Task 7: Update Plan Status

**Files:**
- Modify: `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md` — update Phase 2 status

**Step 1: Update status table**

In the adoption plan, update the Phase 2 row:

```
| 2 — Data Contract | Complete (2026-04-18) | — | — | All market tools envelope-wrapped; stale-refusal prompt rule in place |
```

**Step 2: Commit**

```bash
git add docs/plans/2026-04-17-agentic-harness-primitive-adoption.md
git commit -m "docs: mark Phase 2 complete in adoption plan"
```

---

## Verification Checklist

After all tasks, confirm these invariants hold:

- [ ] `grep -n 'wrap_market_result' backend/app/lib/agent/builtin_tools.py` shows every market-read tool wrapped
- [ ] `handle_get_quote` returns `{"data": {...}, "meta": {"is_stale": ...}}` structure
- [ ] Stale data (fetched_at > TTL ago) produces `is_stale: true`
- [ ] Error responses are NOT wrapped in envelopes
- [ ] System prompt contains "is_stale" freshness rule
- [ ] Non-market tools (create_watchlist, propose_action, etc.) are unchanged
- [ ] All existing tests pass (no regressions from Phase 0 / Phase 1)

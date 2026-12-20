"""Tests for the ``register_domain`` composite-tool convention and the
``watchlist`` composite that proves it end to end (epic #217, issue #218).

``register_domain`` derives a single ``Tool`` from a set of per-operation
``Op`` specs: the ``operation`` enum, the merged flat input schema, the dispatch
handler, a per-operation ``activity_template``, and a ``dynamic_classification``
(op -> class) resolved through the existing permission hook.

The parity guard (``test_every_watchlist_op_reachable``) is written so the six
deferred composites (portfolio/etf/workspace/system/stocks/markets) can reuse it
as a regression guard — it walks a table, it is not one-off.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.permissions import Allow, Ask, resolve
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)


@pytest.fixture
def ctx():
    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


# ── The watchlist op -> (legacy handler name, classification) contract ──────
# Single source of truth for the tests below AND the reusable parity guard.
WATCHLIST_OPS = {
    "list": ("handle_get_watchlists", ToolClassification.READ),
    "items": ("handle_get_watchlist_items", ToolClassification.READ),
    "create": ("handle_create_watchlist", ToolClassification.WRITE),
    "add": ("handle_add_to_watchlist", ToolClassification.WRITE),
    "remove": ("handle_remove_from_watchlist", ToolClassification.WRITE),
    "performance": ("handle_watchlist_performance", ToolClassification.READ),
    "delete": ("handle_delete_watchlist", ToolClassification.DESTRUCTIVE),
}

# Minimal valid input per op (satisfies each op's required params).
WATCHLIST_VALID_INPUT = {
    "list": {},
    "items": {"watchlist_id": 1},
    "create": {"name": "Tech"},
    "add": {"watchlist_id": 1, "symbol": "AAPL"},
    "remove": {"watchlist_id": 1, "symbol": "AAPL"},
    "performance": {},
    "delete": {"watchlist_id": 1},
}


# ── register_domain: the machinery ──────────────────────────────────────────


class TestRegisterDomain:
    def test_registers_exactly_one_tool(self):
        """A domain with N operations registers ONE Tool, not N."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo domain",
            params={},
            operations={
                "read_op": Op(_ok_handler, ToolClassification.READ, "Reading"),
                "write_op": Op(_ok_handler, ToolClassification.WRITE, "Writing"),
            },
        )
        assert reg.names == {"demo"}
        assert isinstance(reg.get("demo"), Tool)

    def test_operation_enum_derived_from_specs(self):
        """The merged schema exposes a required ``operation`` enum of exactly
        the spec keys."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={"foo": {"type": "string"}},
            operations={
                "a": Op(_ok_handler, ToolClassification.READ),
                "b": Op(_ok_handler, ToolClassification.WRITE),
            },
        )
        schema = reg.get("demo").input_schema
        assert schema["required"] == ["operation"]
        assert set(schema["properties"]["operation"]["enum"]) == {"a", "b"}
        # Flat superset: the shared params sit alongside operation, not nested.
        assert "foo" in schema["properties"]

    def test_dynamic_classification_maps_op_to_class(self):
        """dynamic_classification returns each op's declared class."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={},
            operations={
                "r": Op(_ok_handler, ToolClassification.READ),
                "w": Op(_ok_handler, ToolClassification.WRITE),
                "d": Op(_ok_handler, ToolClassification.DESTRUCTIVE),
            },
        )
        classify = reg.get("demo").dynamic_classification
        assert classify({"operation": "r"}) == ToolClassification.READ
        assert classify({"operation": "w"}) == ToolClassification.WRITE
        assert classify({"operation": "d"}) == ToolClassification.DESTRUCTIVE

    def test_dynamic_classification_fails_closed_to_write(self):
        """An unknown/missing operation classifies WRITE (fail closed), so it
        resolves to Ask rather than silently auto-allowing."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={},
            operations={"r": Op(_ok_handler, ToolClassification.READ)},
        )
        classify = reg.get("demo").dynamic_classification
        assert classify({"operation": "nope"}) == ToolClassification.WRITE
        assert classify({}) == ToolClassification.WRITE

    @pytest.mark.asyncio
    async def test_dispatch_calls_the_ops_handler(self, ctx):
        """The composite handler routes to the matching op's handler and
        passes the input through unchanged."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        seen = {}

        async def _capture(inp, c):
            seen["input"] = inp
            return ToolResult(output={"ran": "capture"})

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={"foo": {"type": "string"}},
            operations={"go": Op(_capture, ToolClassification.READ)},
        )
        result = await reg.get("demo").handler({"operation": "go", "foo": "bar"}, ctx)
        assert result.output == {"ran": "capture"}
        assert seen["input"] == {"operation": "go", "foo": "bar"}

    @pytest.mark.asyncio
    async def test_unknown_operation_is_handler_validated_error(self, ctx):
        """An unknown operation returns a clear ToolResult error, not an
        exception and not a schema rejection."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={},
            operations={"go": Op(_ok_handler, ToolClassification.READ)},
        )
        result = await reg.get("demo").handler({"operation": "bogus"}, ctx)
        assert result.is_error
        assert "bogus" in result.error

    @pytest.mark.asyncio
    async def test_missing_required_param_is_handler_validated_error(self, ctx):
        """A missing required-for-op param returns a clear handler error naming
        the param — NOT a JSON-schema rejection (schema stays flat)."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={"watchlist_id": {"type": "integer"}},
            operations={
                "needs_id": Op(
                    _ok_handler,
                    ToolClassification.READ,
                    required=("watchlist_id",),
                ),
            },
        )
        result = await reg.get("demo").handler({"operation": "needs_id"}, ctx)
        assert result.is_error
        assert "watchlist_id" in result.error

    def test_activity_template_renders_per_operation(self):
        """Per-op activity text resolves from the operation, with input
        interpolation still available."""
        from app.lib.agent.builtin_tools import (
            Op,
            register_domain,
            resolve_activity_text,
        )
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={"name": {"type": "string"}},
            operations={
                "list": Op(_ok_handler, ToolClassification.READ, "Loading list"),
                "create": Op(_ok_handler, ToolClassification.WRITE, "Creating {name}"),
            },
        )
        tool = reg.get("demo")
        assert resolve_activity_text(tool, {"operation": "list"}) == "Loading list"
        assert (
            resolve_activity_text(tool, {"operation": "create", "name": "Tech"})
            == "Creating Tech"
        )

    def test_registration_order_is_deterministic(self):
        """The operation enum order is stable across builds (prompt-cache
        invariant): same specs -> same enum ordering."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        def _enum(order):
            reg = ToolRegistry()
            register_domain(
                reg,
                name="demo",
                description="demo",
                params={},
                operations={k: Op(_ok_handler, ToolClassification.READ) for k in order},
            )
            return reg.get("demo").input_schema["properties"]["operation"]["enum"]

        # Insertion order of the dict must not leak into the emitted enum.
        assert _enum(["b", "a", "c"]) == _enum(["c", "b", "a"])

    def test_dynamic_render_hint_maps_op_to_hint(self):
        """When ops declare a per-op ``render_hint``, the composite exposes a
        ``dynamic_render_hint`` that resolves op -> hint (op without one -> None,
        the raw-JSON fallback). This is how a heterogeneous domain (quote_card /
        chart / table) keeps per-op rendering under one tool (epic #217)."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={},
            operations={
                "carded": Op(
                    _ok_handler, ToolClassification.READ, render_hint="quote_card"
                ),
                "charted": Op(
                    _ok_handler, ToolClassification.READ, render_hint="chart"
                ),
                "plain": Op(_ok_handler, ToolClassification.READ),
            },
        )
        hint = reg.get("demo").dynamic_render_hint
        assert hint({"operation": "carded"}) == "quote_card"
        assert hint({"operation": "charted"}) == "chart"
        assert hint({"operation": "plain"}) is None
        # Unknown/missing op -> no hint, never an error.
        assert hint({"operation": "nope"}) is None
        assert hint({}) is None

    def test_dynamic_render_hint_absent_when_no_op_declares_one(self):
        """A domain whose ops declare NO per-op hint installs no
        ``dynamic_render_hint`` — so the composite-level static ``render_hint``
        still applies (protects the watchlist='table' path from regressing)."""
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.tool_registry import ToolRegistry

        reg = ToolRegistry()
        register_domain(
            reg,
            name="demo",
            description="demo",
            params={},
            operations={"r": Op(_ok_handler, ToolClassification.READ)},
            render_hint="table",
        )
        tool = reg.get("demo")
        assert tool.dynamic_render_hint is None
        assert tool.render_hint == "table"


# ── watchlist composite: the proving vertical ───────────────────────────────


class TestWatchlistComposite:
    def test_composite_registered_legacy_tools_gone(self):
        """One ``watchlist`` tool exists; the six legacy per-op tools do not."""
        reg = build_builtin_registry()
        assert reg.get("watchlist") is not None
        for legacy in (
            "get_watchlists",
            "get_watchlist_items",
            "create_watchlist",
            "add_to_watchlist",
            "remove_from_watchlist",
            "delete_watchlist",
        ):
            assert reg.get(legacy) is None, f"legacy {legacy} still registered"

    def test_composite_exposes_all_six_operations(self):
        reg = build_builtin_registry()
        enum = reg.get("watchlist").input_schema["properties"]["operation"]["enum"]
        assert set(enum) == set(WATCHLIST_OPS)

    @pytest.mark.parametrize(
        "op,expected",
        [
            ("list", Allow),
            ("items", Allow),
            ("create", Ask),
            ("add", Ask),
            ("remove", Ask),
            ("delete", Ask),
        ],
    )
    def test_permission_resolves_per_operation(self, op, expected):
        """READ ops -> Allow; WRITE/DESTRUCTIVE ops -> Ask, through the real
        permission resolver + dynamic_classification hook."""
        reg = build_builtin_registry()
        tool = reg.get("watchlist")
        decision = resolve(tool, {"operation": op}, config={})
        assert isinstance(decision, expected), (
            f"{op} should resolve to {expected.__name__}"
        )

    def test_delete_activity_text_is_delete_specific(self):
        from app.lib.agent.builtin_tools import resolve_activity_text

        reg = build_builtin_registry()
        tool = reg.get("watchlist")
        assert resolve_activity_text(tool, {"operation": "delete"}) == (
            "Deleting watchlist"
        )
        assert resolve_activity_text(tool, {"operation": "list"}) == (
            "Loading your watchlists"
        )

    @pytest.mark.asyncio
    async def test_empty_watchlist_list_is_not_an_error(self, ctx):
        """No watchlists -> clean empty list, NOT an error."""
        ctx.db.query.return_value.filter.return_value.all.return_value = []
        reg = build_builtin_registry()
        result = await reg.get("watchlist").handler({"operation": "list"}, ctx)
        assert not result.is_error
        assert result.output == []

    @pytest.mark.asyncio
    async def test_unknown_watchlist_id_is_clear_error(self, ctx):
        """items on a non-existent id -> the legacy handler's clear error."""
        ctx.db.query.return_value.filter.return_value.first.return_value = None
        reg = build_builtin_registry()
        result = await reg.get("watchlist").handler(
            {"operation": "items", "watchlist_id": 999}, ctx
        )
        assert result.is_error
        assert "not found" in result.error.lower()

    @pytest.mark.asyncio
    async def test_missing_required_param_per_op_handler_validated(self, ctx):
        """``items`` without ``watchlist_id`` -> handler-validated error naming
        the param, not a KeyError and not a schema rejection."""
        reg = build_builtin_registry()
        result = await reg.get("watchlist").handler({"operation": "items"}, ctx)
        assert result.is_error
        assert "watchlist_id" in result.error

    def test_delete_still_gated_under_headless_run_lockdown(self):
        """Folding delete into the composite retired the ``delete_watchlist``
        entry in the headless briefing/views RUN_DENY lists. The DESTRUCTIVE ->
        Ask classification is the real gate: a headless run still cannot delete
        (Ask files a PendingAction and never auto-executes), so the retired deny
        string is not a hole. Guard the classification here."""
        from app.lib.briefing.runner import RUN_DENY as BRIEFING_DENY

        reg = build_builtin_registry()
        tool = reg.get("watchlist")
        # Even with the (now inert) legacy string present in the deny list, the
        # composite's delete op resolves to Ask, not Allow.
        config = {"permissions": {"deny": list(BRIEFING_DENY), "allow": []}}
        decision = resolve(tool, {"operation": "delete"}, config=config)
        assert isinstance(decision, Ask)

    @pytest.mark.asyncio
    async def test_every_watchlist_op_reachable(self, ctx, monkeypatch):
        """PARITY GUARD (reusable): every legacy op is reachable through the
        composite and dispatches to its original ``handle_*`` function.

        Shape this as a table walk so portfolio/etf/workspace/system/stocks/
        markets can reuse it by swapping WATCHLIST_OPS for their own op table.
        """
        import app.lib.agent.builtin_tools as bt

        reg = build_builtin_registry()
        tool = reg.get("watchlist")

        for op, (handler_name, _class) in WATCHLIST_OPS.items():
            spy = AsyncMock(return_value=ToolResult(output={"op": op}))
            monkeypatch.setattr(bt, handler_name, spy)
            # Rebuild so the composite captures the patched handler references.
            reg2 = build_builtin_registry()
            result = await reg2.get("watchlist").handler(
                {"operation": op, **WATCHLIST_VALID_INPUT[op]}, ctx
            )
            assert not result.is_error, f"{op} errored: {result.error}"
            assert spy.await_count == 1, f"{op} did not reach {handler_name}"
        # Keep tool referenced so the intent (one composite) is explicit.
        assert tool.name == "watchlist"


# ── stocks composite: single-symbol market-data fold (#220) ─────────────────
# op -> (legacy handler name, classification, per-op render hint). Single source
# of truth for the tests below AND the reusable parity guard.
STOCKS_OPS = {
    "quote": ("handle_get_quote", ToolClassification.READ, "quote_card"),
    "history": ("handle_get_price_history", ToolClassification.READ, "chart"),
    "metrics": ("handle_get_stock_metrics", ToolClassification.READ, None),
    "fundamentals": ("handle_get_fundamentals", ToolClassification.READ, None),
    "earnings": ("handle_get_earnings", ToolClassification.READ, "table"),
    "insider_trades": ("handle_get_insider_trades", ToolClassification.READ, "table"),
    "search": ("handle_search_symbol", ToolClassification.READ, None),
    "sql": ("handle_query_market_data", ToolClassification.READ, "table"),
}

# Minimal valid input per op. NOTE search uses `query` (search term) while sql
# uses `sql` (SQL text) — distinct params in the flat schema, not one shared key.
STOCKS_VALID_INPUT = {
    "quote": {"symbol": "AAPL"},
    "history": {"symbol": "AAPL"},
    "metrics": {"symbol": "AAPL"},
    "fundamentals": {"symbol": "AAPL"},
    "earnings": {"symbol": "AAPL"},
    "insider_trades": {"symbol": "AAPL"},
    "search": {"query": "apple"},
    "sql": {"sql": "SELECT 1"},
}


class TestStocksComposite:
    def test_composite_registered_legacy_tools_gone(self):
        """One ``stocks`` tool exists; the five legacy per-op tools do not."""
        reg = build_builtin_registry()
        assert reg.get("stocks") is not None
        for legacy in (
            "get_quote",
            "get_price_history",
            "get_stock_metrics",
            "search_symbol",
            "query_market_data",
        ):
            assert reg.get(legacy) is None, f"legacy {legacy} still registered"

    def test_composite_exposes_all_five_operations(self):
        reg = build_builtin_registry()
        enum = reg.get("stocks").input_schema["properties"]["operation"]["enum"]
        assert set(enum) == set(STOCKS_OPS)

    @pytest.mark.parametrize("op", list(STOCKS_OPS))
    def test_every_op_is_read_and_resolves_to_allow(self, op):
        """All five ops are READ, so each auto-allows through the real resolver +
        dynamic_classification hook (no Ask on a read)."""
        reg = build_builtin_registry()
        decision = resolve(reg.get("stocks"), {"operation": op}, config={})
        assert isinstance(decision, Allow), f"{op} should resolve to Allow"

    def test_render_hint_is_per_operation(self):
        """Folding quote/history/sql under one tool preserves their distinct
        render hints per operation (quote_card / chart / table); metrics/search
        stay unhinted — no behavior change per op (#220)."""
        reg = build_builtin_registry()
        hint = reg.get("stocks").dynamic_render_hint
        for op, (_h, _c, expected) in STOCKS_OPS.items():
            assert hint({"operation": op}) == expected, (
                f"{op} hint should be {expected}"
            )

    @pytest.mark.asyncio
    async def test_missing_symbol_is_handler_validated_error(self, ctx):
        """``quote`` without ``symbol`` -> clear handler-validated error naming
        the param, not a JSON-schema rejection and not a KeyError."""
        reg = build_builtin_registry()
        result = await reg.get("stocks").handler({"operation": "quote"}, ctx)
        assert result.is_error
        assert "symbol" in result.error

    @pytest.mark.asyncio
    async def test_sql_op_rejects_non_select(self, ctx):
        """The sql op still enforces the read-only write-block through the
        unchanged ``handle_query_market_data`` guard."""
        reg = build_builtin_registry()
        result = await reg.get("stocks").handler(
            {"operation": "sql", "sql": "DELETE FROM daily_prices"}, ctx
        )
        assert result.is_error
        assert "SELECT" in result.error

    @pytest.mark.asyncio
    async def test_every_stocks_op_reachable(self, ctx, monkeypatch):
        """PARITY GUARD: every legacy op is reachable through the composite and
        dispatches to its original ``handle_*`` (the sql op bridges its ``sql``
        param to the handler's ``query`` without touching the handler)."""
        import app.lib.agent.builtin_tools as bt

        for op, (handler_name, _class, _hint) in STOCKS_OPS.items():
            spy = AsyncMock(return_value=ToolResult(output={"op": op}))
            monkeypatch.setattr(bt, handler_name, spy)
            # Rebuild so the composite captures the patched handler references.
            reg2 = build_builtin_registry()
            result = await reg2.get("stocks").handler(
                {"operation": op, **STOCKS_VALID_INPUT[op]}, ctx
            )
            assert not result.is_error, f"{op} errored: {result.error}"
            assert spy.await_count == 1, f"{op} did not reach {handler_name}"


# ── workspace composite: unified-notes fold (save/get/search) (#223) ─────────
# op -> (dispatch handler name, classification). Single source of truth for the
# tests below AND the reusable parity guard. ``save`` routes to a branching
# dispatcher (handle_workspace_save) that composes template="research" to a view
# or delegates a plain view to handle_save_view; ``get``/``search`` reuse the
# unified view surface (dual-read folds legacy research/*.md in, #222).
WORKSPACE_OPS = {
    "save": ("handle_workspace_save", ToolClassification.WRITE),
    "get": ("handle_get_view", ToolClassification.READ),
    "search": ("handle_search_views", ToolClassification.READ),
    "run": ("handle_workspace_run", ToolClassification.WRITE),
    "delete": ("handle_workspace_delete", ToolClassification.DESTRUCTIVE),
}

# Minimal input per op. Handlers are spied in the parity guard, so these only
# need to route (Op-level required is empty — every op is handler-validated).
WORKSPACE_VALID_INPUT = {
    "save": {"slug": "x", "view": {"title": "X", "blocks": []}},
    "get": {},
    "search": {},
    "run": {"slug": "x"},
    "delete": {"slug": "x"},
}


class TestWorkspaceComposite:
    def test_composite_registered_legacy_tools_gone(self):
        """One ``workspace`` tool exists; the four legacy note tools do not."""
        reg = build_builtin_registry()
        assert reg.get("workspace") is not None
        for legacy in ("save_research", "get_research", "save_view", "get_view"):
            assert reg.get(legacy) is None, f"legacy {legacy} still registered"

    def test_composite_exposes_save_get_search(self):
        reg = build_builtin_registry()
        enum = reg.get("workspace").input_schema["properties"]["operation"]["enum"]
        assert set(enum) == set(WORKSPACE_OPS)
        # Sorted enum (prompt-cache invariant): insertion order can't leak.
        assert enum == ["delete", "get", "run", "save", "search"]

    @pytest.mark.parametrize(
        "op,expected",
        [
            ("save", Ask),
            ("run", Ask),
            ("delete", Ask),
            ("get", Allow),
            ("search", Allow),
        ],
    )
    def test_permission_resolves_per_operation(self, op, expected):
        """save -> WRITE -> Ask; get/search -> READ -> Allow, through the real
        permission resolver + dynamic_classification hook."""
        reg = build_builtin_registry()
        decision = resolve(reg.get("workspace"), {"operation": op}, config={})
        assert isinstance(decision, expected), (
            f"{op} should resolve to {expected.__name__}"
        )

    @pytest.mark.asyncio
    async def test_missing_required_param_is_handler_validated_error(self, ctx):
        """A plain ``save`` (no template) with no ``view`` -> the legacy
        handler's clear "missing required field" error, not a schema rejection
        and not a KeyError escaping the dispatcher."""
        reg = build_builtin_registry()
        result = await reg.get("workspace").handler({"operation": "save"}, ctx)
        assert result.is_error
        assert "view" in result.error

    @pytest.mark.asyncio
    async def test_every_workspace_op_reachable(self, ctx, monkeypatch):
        """PARITY GUARD: every op is reachable through the composite and
        dispatches to its handler (save -> handle_workspace_save, get ->
        handle_get_view, search -> handle_search_views)."""
        import app.lib.agent.builtin_tools as bt

        for op, (handler_name, _class) in WORKSPACE_OPS.items():
            spy = AsyncMock(return_value=ToolResult(output={"op": op}))
            monkeypatch.setattr(bt, handler_name, spy)
            # Rebuild so the composite captures the patched handler references.
            reg2 = build_builtin_registry()
            result = await reg2.get("workspace").handler(
                {"operation": op, **WORKSPACE_VALID_INPUT[op]}, ctx
            )
            assert not result.is_error, f"{op} errored: {result.error}"
            assert spy.await_count == 1, f"{op} did not reach {handler_name}"


async def _ok_handler(inp, ctx):
    return ToolResult(output={"ok": True})

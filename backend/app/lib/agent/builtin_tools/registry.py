"""Declarative ToolRegistry assembly and domain-tool registration."""

import logging
from dataclasses import dataclass

from pydantic import BaseModel

from app.lib.agent.builtin_tools.market import (
    handle_filings_facts,
    handle_filings_list,
    handle_filings_read,
    handle_get_earnings,
    handle_get_fundamentals,
    handle_get_insider_trades,
    handle_get_market_internals,
    handle_get_price_history,
    handle_get_quote,
    handle_get_stock_metrics,
    handle_macro_search,
    handle_macro_series,
    handle_query_market_data,
    handle_search_symbol,
)
from app.lib.agent.builtin_tools.memory import (
    handle_add_model,
    handle_forget_fact,
    handle_get_news_items,
    handle_get_signal_convergence,
    handle_get_signal_history,
    handle_get_user_memory,
    handle_propose_action,
    handle_record_signals,
    handle_remember_fact,
    handle_search_conversations,
)
from app.lib.agent.builtin_tools.portfolio import (
    handle_add_to_watchlist,
    handle_create_watchlist,
    handle_delete_watchlist,
    handle_get_portfolio,
    handle_get_portfolio_positions,
    handle_get_portfolio_summary,
    handle_get_watchlist_items,
    handle_get_watchlists,
    handle_remove_from_watchlist,
    handle_undo_last_action,
    handle_watchlist_performance,
)
from app.lib.agent.builtin_tools.workspace import (
    handle_alerts_create,
    handle_alerts_delete,
    handle_alerts_disable,
    handle_alerts_list,
    handle_alerts_rearm,
    handle_alerts_update,
    handle_calendar,
    handle_create_monitor,
    handle_delete_script,
    handle_export_report,
    handle_get_view,
    handle_heartbeat,
    handle_list_scheduled_jobs,
    handle_list_scripts,
    handle_run_script,
    handle_save_script,
    handle_save_view,
    handle_search_views,
    handle_skill,
    handle_web_fetch,
    handle_web_search,
    handle_workspace_delete,
    handle_workspace_run,
    handle_workspace_save,
)
from app.lib.agent.result_models import BUILTIN_RESULT_MODELS, UntypedToolResult
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolHandler,
    ToolResult,
)
from app.lib.agent.tool_registry import ToolRegistry

logger = logging.getLogger(__name__)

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
    "skill_manage": ("skills",),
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
    import app.lib.agent.builtin_tools as bt

    return await bt.handle_query_market_data({**input, "query": input.get("sql", "")}, ctx)


def build_builtin_registry() -> ToolRegistry:
    """Build and return a ToolRegistry with all builtin tools registered."""
    import app.lib.agent.builtin_tools as bt

    registry = ToolRegistry()

    # Import TOOL_DEFINITIONS for schemas
    from app.lib.agent.tools import TOOL_DEFINITIONS

    # Build a lookup of name -> definition for input_schema/description
    defs = {d["name"]: d for d in TOOL_DEFINITIONS}

    # (name, handler, classification, display_name, activity_template) tuples
    tool_specs = [
        (
            "get_user_memory",
            bt.handle_get_user_memory,
            ToolClassification.READ,
            "User Memory",
            "Recalling your preferences",
        ),
        (
            "forget_fact",
            bt.handle_forget_fact,
            ToolClassification.DESTRUCTIVE,
            "Forget Fact",
            "Forgetting fact {fact_id}",
        ),
        (
            "skill",
            bt.handle_skill,
            ToolClassification.READ,
            "Skill",
            "Loading skill {skill}",
        ),
        (
            "heartbeat",
            bt.handle_heartbeat,
            ToolClassification.WRITE,
            "Heartbeat",
            None,
        ),
        (
            "propose_action",
            bt.handle_propose_action,
            ToolClassification.WRITE,
            "Propose Action",
            None,
        ),
        (
            "create_monitor",
            bt.handle_create_monitor,
            ToolClassification.WRITE,
            "Create Monitor",
            "Setting up monitor for {symbol}",
        ),
        (
            "export_report",
            bt.handle_export_report,
            ToolClassification.WRITE,
            "Export Report",
            "Exporting report: {title}",
        ),
        (
            "undo_last_action",
            bt.handle_undo_last_action,
            ToolClassification.DESTRUCTIVE,
            "Undo Last Action",
            "Undoing the last agent mutation",
        ),
        (
            "get_portfolio",
            bt.handle_get_portfolio,
            ToolClassification.READ,
            "Portfolio",
            "Loading portfolio",
        ),
        (
            "web_search",
            bt.handle_web_search,
            ToolClassification.READ,
            "Web Search",
            "Searching the web for {query}",
        ),
        (
            "web_fetch",
            bt.handle_web_fetch,
            ToolClassification.READ,
            "Web Fetch",
            "Reading {url}",
        ),
        (
            "save_script",
            bt.handle_save_script,
            ToolClassification.WRITE,
            "Save Script",
            "Saving script: {slug}",
        ),
        (
            "list_scripts",
            bt.handle_list_scripts,
            ToolClassification.READ,
            "List Scripts",
            None,
        ),
        (
            "delete_script",
            bt.handle_delete_script,
            ToolClassification.DESTRUCTIVE,
            "Delete Script",
            "Deleting script {slug}",
        ),
        (
            "calendar",
            bt.handle_calendar,
            ToolClassification.READ,
            "Market Calendar",
            "Checking market calendar",
        ),
        (
            "list_scheduled_jobs",
            bt.handle_list_scheduled_jobs,
            ToolClassification.READ,
            "Scheduled Jobs",
            "Inspecting scheduled jobs",
        ),
        (
            "get_news_items",
            bt.handle_get_news_items,
            ToolClassification.READ,
            "Get News",
            None,
        ),
        (
            "get_market_internals",
            bt.handle_get_market_internals,
            ToolClassification.READ,
            "Market Internals",
            "Reading market internals",
        ),
        (
            "get_signal_history",
            bt.handle_get_signal_history,
            ToolClassification.READ,
            "Signal History",
            None,
        ),
        (
            "get_signal_convergence",
            bt.handle_get_signal_convergence,
            ToolClassification.READ,
            "Signal Convergence",
            None,
        ),
        (
            "search_conversations",
            bt.handle_search_conversations,
            ToolClassification.READ,
            "Search Conversations",
            "Recalling past conversations",
        ),
        (
            "record_signals",
            bt.handle_record_signals,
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
                bt.handle_get_watchlists,
                ToolClassification.READ,
                "Loading your watchlists",
            ),
            "items": Op(
                bt.handle_get_watchlist_items,
                ToolClassification.READ,
                "Fetching watchlist stocks",
                required=("watchlist_id",),
            ),
            "create": Op(
                bt.handle_create_watchlist,
                ToolClassification.WRITE,
                "Creating watchlist: {name}",
                required=("name",),
            ),
            "add": Op(
                bt.handle_add_to_watchlist,
                ToolClassification.WRITE,
                "Adding {symbol} to watchlist",
                required=("watchlist_id", "symbol"),
            ),
            "remove": Op(
                bt.handle_remove_from_watchlist,
                ToolClassification.WRITE,
                "Removing {symbol} from watchlist",
                required=("watchlist_id", "symbol"),
            ),
            "performance": Op(
                bt.handle_watchlist_performance,
                ToolClassification.READ,
                "Ranking watchlist performance",
            ),
            "delete": Op(
                bt.handle_delete_watchlist,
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
            "Single-symbol or batch market data and cache queries. Pass an `operation`:\n"
            "- `quote`: latest price, change, volume, 200-day MA for one `symbol` or "
            "batch `symbols[]` (up to 15; yfinance quotes may be ~15-min delayed — cite "
            "`meta.as_of`). Upper-case tickers; don't repeat in one query.\n"
            "- `history`: closes for trend/charting (`symbol` or batch `symbols[]` up to "
            "15). Default 6 months daily. For research pass `months` (up to 600) with "
            "`interval`='1mo' or '1wk' (daily is capped at 24 months) and `adjusted`=true "
            "for total return (dividends/splits).\n"
            "- `metrics`: composite per-stock performance (multi-period returns), "
            "technicals (vol, RSI-14, ATR%, dist MA-200, 52w), and valuation (P/E, "
            "mktcap, div yield) in one call (`symbol` or batch `symbols[]` up to 15). "
            "Pass `sections` to trim to a subset.\n"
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
                bt.handle_get_quote,
                ToolClassification.READ,
                "Fetching quote(s)",
                render_hint="quote_card",
            ),
            "history": Op(
                bt.handle_get_price_history,
                ToolClassification.READ,
                "Loading price history",
                render_hint="chart",
            ),
            "metrics": Op(
                bt.handle_get_stock_metrics,
                ToolClassification.READ,
                "Computing stock metrics",
            ),
            "fundamentals": Op(
                bt.handle_get_fundamentals,
                ToolClassification.READ,
                "Fetching fundamentals for {symbol}",
                required=("symbol",),
            ),
            "earnings": Op(
                bt.handle_get_earnings,
                ToolClassification.READ,
                "Fetching earnings history for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "insider_trades": Op(
                bt.handle_get_insider_trades,
                ToolClassification.READ,
                "Fetching SEC Form 4 insider trades for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "search": Op(
                bt.handle_search_symbol,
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
    # verbatim (bt.handle_save_view, unchanged); `get`/`search` read the unified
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
            "- `series`: observations for one `series_id` or batch `series_ids[]` "
            "(up to 10; optional start/end YYYY-MM-DD, frequency d/w/m/q/a). Results "
            "are also stored in the `fred_observations` table for `stocks sql` joins.\n"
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
                bt.handle_macro_series,
                ToolClassification.READ,
                "Fetching FRED macro series",
            ),
            "search": Op(
                bt.handle_macro_search,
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
                bt.handle_filings_list,
                ToolClassification.READ,
                "Listing SEC filings for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "facts": Op(
                bt.handle_filings_facts,
                ToolClassification.READ,
                "Fetching SEC XBRL financials for {symbol}",
                required=("symbol",),
                render_hint="table",
            ),
            "read": Op(
                bt.handle_filings_read,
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
                bt.handle_workspace_save,
                ToolClassification.WRITE,
                "Saving to workspace",
            ),
            "get": Op(
                bt.handle_get_view,
                ToolClassification.READ,
                "Loading workspace notes",
            ),
            "search": Op(
                bt.handle_search_views,
                ToolClassification.READ,
                "Searching workspace notes",
            ),
            "run": Op(
                bt.handle_workspace_run,
                ToolClassification.WRITE,
                "Running workflow for {slug}",
                required=("slug",),
            ),
            "delete": Op(
                bt.handle_workspace_delete,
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
                bt.handle_alerts_list,
                ToolClassification.READ,
                "Listing active alerts",
            ),
            "create": Op(
                bt.handle_alerts_create,
                ToolClassification.WRITE,
                "Creating {condition_type} alert for {symbol}",
                required=("symbol", "condition_type"),
            ),
            "update": Op(
                bt.handle_alerts_update,
                ToolClassification.WRITE,
                "Updating alert #{alert_id}",
                required=("alert_id",),
            ),
            "rearm": Op(
                bt.handle_alerts_rearm,
                ToolClassification.WRITE,
                "Re-arming alert #{alert_id}",
                required=("alert_id",),
            ),
            "disable": Op(
                bt.handle_alerts_disable,
                ToolClassification.WRITE,
                "Disabling alert #{alert_id}",
                required=("alert_id",),
            ),
            "delete": Op(
                bt.handle_alerts_delete,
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
            handler=bt.handle_run_script,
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
            handler=bt.handle_remember_fact,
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
            handler=bt.handle_add_model,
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

    from app.lib.agent.skill_manage import (
        SKILL_MANAGE_SCHEMA,
        classify_skill_manage,
        handle_skill_manage,
    )

    registry.register(
        Tool(
            name="skill_manage",
            description=(
                "Create, patch, pin, archive, or inspect usage of agent-authored "
                "skills under the 'agent-' namespace (~/.nirvana/skills/agent-<slug>/). "
                "Human-authored skills are read-only and cannot be modified."
            ),
            input_schema=SKILL_MANAGE_SCHEMA,
            result_model=BUILTIN_RESULT_MODELS["skill_manage"],
            classification=ToolClassification.WRITE,
            dynamic_classification=classify_skill_manage,
            handler=handle_skill_manage,
            display_name="Manage Agent Skills",
            activity_template="Managing skill {slug} ({op})",
        )
    )

    return registry

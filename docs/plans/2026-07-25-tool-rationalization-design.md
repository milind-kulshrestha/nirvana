# Tool Rationalization — Design

**Date:** 2026-07-25
**Status:** Design approved; not yet implemented
**Scope:** Collapse the agent's ~37 builtin tools into ~9 composite domain tools, backed by a registration convention that keeps future data domains (crypto, macro, news) cheap to add.

This is Track A of a larger effort (tools first, then the Nirvana constitution / system prompt). Memory + cross-conversation search is a separate track.

---

## Motivation

The agent registry has grown to **~37 tools** (`build_builtin_registry()` in
`backend/app/lib/agent/builtin_tools.py:1330`). The system prompt's tool catalog
is ~90% of Layer 1, one paragraph per tool. This hurts three things:

- **Model selection accuracy** — too many tools confuse tool choice; the
  Anthropic guidance is clarity over count.
- **Prompt size / cache** — the tool block renders at position 0 (before
  `system`); a large, churny catalog is dead weight on every request.
- **Extensibility** — adding crypto/macro/news today means hand-wiring a new
  tool + schema + handler + permission classification each time.

The rationalization is well-motivated and low-risk because the two mechanisms it
depends on already exist in the codebase (see Guarantees).

## Decisions locked

1. **Track A = tools, then constitution.** The tool surface shapes the prompt;
   the constitution reads cleaner on a clean surface.
2. **~9 composite domain tools**, down from ~37.
3. **Registry convention now; per-domain shape deferred.** Build the
   `register_domain` path now. Each future data domain (crypto/macro/news)
   picks its own shape when it lands (own tool vs shared vs folded).
4. **Do not build** tool-search / `defer_loading`, `oneOf` conditional schemas,
   or the crypto/macro/news providers yet (YAGNI).

## The two-axis insight

Tools split along two axes with very different growth rates:

- **App-state axis** — `watchlist`, `portfolio`, `etf`, `workspace`, `system`.
  These are Nirvana *surfaces*. Stable; they won't multiply. Domain-per-tool is
  correct and won't creep.
- **Market-data axis** — `stocks`, `markets`, and future `crypto`/`macro`/`news`.
  These are *data sources*. This is the axis that multiplies, so all the
  extensibility pressure lives here. The plumbing already exists:
  `backend/app/lib/market_data.py` is the single envelope-wrapping entry point
  for every provider, so a new domain is "register a provider + expose a
  composite tool," not a rewrite.

## Target tool surface (v1)

**App-state tools (stable, domain-per-tool):**

| Tool | Operations | Folds |
|---|---|---|
| `watchlist` | list, items, create, add, remove, delete | 6 |
| `portfolio` | positions, summary | 2 |
| `etf` | snapshot, holdings, add, remove | 4 |
| `workspace` | research·get/save, view·get/save, news_items, signals·get/record | 7 |
| `system` | memory, action, monitor, report, heartbeat, skill | 6 |

**Market-data tools (registry-backed — the extensible axis):**

| Tool | Operations | Folds |
|---|---|---|
| `stocks` | quote, history, metrics(sections), search, sql | 5 |
| `markets` | prediction: search, get, arbitrage | 3 |

**Standalone (unchanged):**

- `web_search` — external, model already knows it well.
- `code` — `execute_python`, `run_script`, `save_script`, `list_scripts`.
  Kept separate because it carries per-script dynamic classification (the "agent
  that codes" layer); folding it into `system` would fight that design.

**~9 tools, from ~37.** `markets` deliberately *is* the template a future
`crypto` domain copies — it proves the registration path before it's needed.

### Judgment calls (approved)

- `code` stays its own tool, not inside `system`.
- `stocks` absorbs `query_market_data` (SQL) as an operation rather than leaving
  it standalone.
- `get_news_items` (reads already-pulled briefing news, app-state) lives in
  `workspace`. A future `news` *data-source* domain (fetch/search) is a separate
  registry provider — no conflict.

## Guarantees

1. **No capability dropped.** All ~37 operations survive as operations on a
   composite. The existing `handle_*` functions become internal dispatch
   targets, not deletions. (Honors the project's hard rule: restyle ≠ remove.)
2. **Writes stay gated.** Each composite carries a `dynamic_classification` that
   maps its `operation` → READ / WRITE / DESTRUCTIVE. This hook already exists:
   `resolve()` in `backend/app/lib/agent/permissions.py:94-107` calls
   `tool.dynamic_classification(tool_input)` (failing closed to WRITE on error),
   exactly as `execute_python` (`code_execution.classify_tool_input`) and
   `run_script` (`scripts.classify_run_script_input`) do today
   (`builtin_tools.py:1606-1645`). Read operations resolve to Allow; write /
   destructive resolve to Ask.

## Mechanics

### Composite schema: operation-dispatch, flat, handler-validated

Each composite takes a required `operation` enum plus a flat superset of optional
params. The handler switches on `operation` and calls the existing `handle_*`
function. Required-params-per-op are validated in the handler with a clear error
message — **not** encoded as JSON-schema `oneOf` conditionals (Claude handles
flat, well-described schemas fine; `oneOf` adds schema bloat and fragments the
prompt cache).

The read-only fan-out shape already used by `get_stock_metrics` (a `sections[]`
enum that trims the payload, `tools.py`) is just a special case — one read
operation with sub-selection. `stocks metrics` keeps it.

### Small dataclass change

`Tool.activity_template` is a single string today
(`builtin_tools.py:1600`). Composites need it per-operation ("Deleting
watchlist" vs "Loading watchlists"). Make it accept a dict keyed by operation
(or a callable). `render_hint` / `affects_resources` stay tool-level for v1 —
don't over-build.

### The registration convention

```python
register_domain(
    name="watchlist",
    description="...when to use each operation...",   # prescriptive
    operations={
        "list":   Op(handle_get_watchlists,   READ,        "Loading your watchlists"),
        "delete": Op(handle_delete_watchlist, DESTRUCTIVE, "Deleting watchlist"),
        # ...
    },
)
```

The factory derives the `operation` enum + merged input schema, builds the
dispatch handler, builds `dynamic_classification` (op → class), and registers
one `Tool`. **Adding crypto later = write its provider behind `market_data.py` +
one `register_domain` call.** That is the whole extension path.

### Description discipline

Operation descriptions must say *when* to call, not just what they do. Opus-tier
models reach for tools conservatively; trigger conditions in the description give
measurable lift. This is where the prompt work concentrates — ~9 well-structured
descriptions replace 37 separate ones.

### Prompt-cache

The tool block renders at position 0 (before `system`). Composite tools = a
smaller, more stable tool block = better cache. The registry must emit tools in
**deterministic order**, and the tool set must not vary per request, or the
tools+system prefix stops caching.

## Non-goals (explicitly deferred)

- Tool-search / `defer_loading` — the escape valve for catalog growth. YAGNI
  until ~10–12 tools; a drop-in later since the registry already owns tool
  emission.
- `oneOf` conditional schemas.
- crypto / macro / news providers.

## Build approach

- **TDD, per project standard.** Each composite gets a failing test first
  (operation dispatch + `dynamic_classification` mapping), then implementation.
- **Migration keeps `handle_*` internal.** The composites wrap existing logic;
  no behavior change per operation. A parity test asserting every legacy
  operation is reachable through a composite is the regression guard.
- **One composite per PR** is the natural slice; `watchlist` (has a
  read/write/destructive spread) is the best first vertical to prove the
  pattern end to end.

## Open items

- Exact `system` operation set — confirm `skill` belongs there vs standalone.
- Whether `activity_template` becomes a dict or a callable (dict is simpler).
- Naming: `markets` (prediction) vs a more specific `prediction_markets`.

## Related tracks (out of scope here)

- Nirvana constitution / system prompt (Track A follow-on).
- Memory system + cross-conversation search + highlight-to-note (separate track).

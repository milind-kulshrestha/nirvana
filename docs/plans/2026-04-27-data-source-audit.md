# Data Source Audit — Pre Phase 1 of Agent Workspace Plan

**Date:** 2026-04-27
**Author:** code review prior to executing `2026-04-23-agent-workspace.md` Phase 1
**Branch:** `feature/agent-workspace`
**Purpose:** Establish ground truth for which external data sources are used where, before extracting them into `lib/providers/`. Resolves two factual mismatches in the agent-workspace plan.

---

## TL;DR

Four external data sources are in use today:

| Source | Access pattern | Where |
|---|---|---|
| **OpenBB SDK** (Python `obb` client, calls FMP under the hood for most endpoints) | `from openbb import obb` | `lib/openbb.py`, `agent/tools.py:463`, `agent/builtin_tools.py:155` |
| **FMP REST (direct)** via `_fmp_get()` to `https://financialmodelingprep.com/stable/` | `httpx.get(...)` | `lib/openbb.py` only (12 call sites) |
| **yfinance** | `import yfinance as yf` | `lib/etf_engine.py` only (3 call sites: `Ticker.info`, `Ticker.history`, `Ticker.get_funds_data`) |
| **SEC EDGAR** (data.sec.gov + www.sec.gov direct REST) | `httpx.get(...)` | `lib/openbb.py` only (insider-trading helpers, lines 706–865) |

A fifth surface — the **FMP MCP server** — runs as a Node.js subprocess (`npx financial-modeling-prep-mcp-server`) lifecycled by `lib/fmp_mcp.py`, but it is **only consumed by the agent** (`harness.py`, `agent/tools.py`), not by app routes. It does not contain any FMP HTTP client code itself.

**Two corrections to the agent-workspace plan:**

1. The plan's "Existing Code to Reuse" table claims the FMP HTTP client lives in `fmp_mcp.py`. **It does not** — `fmp_mcp.py` is a 187-line subprocess manager. The actual FMP client logic is `_fmp_get()` plus all `obb.*(provider="fmp")` calls in `lib/openbb.py`.
2. The plan's Phase 1 risk note lists rewiring targets as `watchlists.py, portfolio.py, etf.py, securities.py`. Of those, **only `securities.py` is a direct openbb consumer.** `watchlists.py` and `portfolio.py` call neither openbb nor any market source. `etf.py` route delegates to `etf_engine.py` which uses yfinance directly.

The actual openbb consumers (= rewire targets for Phase 1) are:

- `app/routes/securities.py` (highest-visibility — symbol pages, watchlist row data)
- `app/routes/market.py` (movers + calendar)
- `app/lib/scheduler.py` (background quote/history refresh)
- `app/lib/agent/builtin_tools.py` (agent read path — important for Phase 3)
- `app/lib/agent/tools.py` (legacy parallel handler set; mostly dead — see "Dead-ish code" below)

---

## Source 1 — OpenBB SDK

OpenBB is a Python wrapper that itself routes to backend providers (FMP, yfinance, intrinio, etc.). All `obb.*` calls in this codebase pass `provider="fmp"`, except `obb.equity.calendar.dividend` which also has FMP set explicitly. So OpenBB is functionally an **FMP wrapper layer** in our usage today — it adds parsing structure but no provider diversity.

### Configuration
- `app/main.py:55` `configure_openbb()` — writes `fmp_api_key` from `~/.nirvana/config.json` into `~/.openbb_platform/user_settings.json` at boot. Without this OpenBB calls fail.

### Call sites (all in `lib/openbb.py` unless noted)

| Function | OpenBB endpoint | Cache | Used by |
|---|---|---|---|
| `get_quote(symbol)` `:59` | `obb.equity.price.quote(provider="fmp")` `:83` | quotes (15min TTL) | `securities.py:100`, `scheduler.py:63`, `builtin_tools.py:60,110,518`, `tools.py:394,434,667` |
| `get_ma_200(symbol)` `:113` | `obb.equity.price.historical(provider="fmp")` `:150` | history | `securities.py:114`, `builtin_tools.py:61`, `tools.py:395` |
| `get_history(symbol, months=6)` `:193` | `obb.equity.price.historical(provider="fmp")` `:236` | history | `securities.py:126`, `scheduler.py:88`, `builtin_tools.py:127`, `tools.py:444` |
| `get_ohlcv(symbol, days=365)` `:277` | `obb.equity.price.historical(provider="fmp")` `:321` | history | `securities.py:139` |
| `get_performance(symbol)` `:363` | `obb.equity.price.performance(provider="fmp")` `:393` | quotes (15min TTL) | `securities.py:150` |
| `get_estimates(symbol)` `:426` | `obb.equity.estimates.consensus(provider="fmp")` `:456` | fundamentals (24h) | `securities.py:161` |
| `get_market_movers(category)` `:485` | `obb.equity.discovery.{active,gainers,losers}(provider="fmp")` `:511-513` | quotes | `market.py:40` |
| `get_calendar_events(event_type, days_ahead)` `:559` | `obb.equity.calendar.earnings(provider="fmp")` `:598` or `obb.equity.calendar.dividend(provider="fmp")` `:604` | (none) | `market.py:89` |
| `obb.equity.search(query, provider="fmp")` | (used inline) | (none) | `agent/tools.py:463`, `agent/builtin_tools.py:155` (ticker symbol search) |

---

## Source 2 — FMP REST (direct)

Direct REST via `_fmp_get(path, params)` → `httpx.get(f"https://financialmodelingprep.com/stable/{path}", ...)`. Defined in `lib/openbb.py:866`. Reads API key from `config_manager.get("fmp_api_key")`.

### FMP plan constraints (from `CLAUDE.md`, MUST NOT regress)
- `/stable/` only — `/api/v3/` returns 403 Legacy.
- `limit` capped at **5** for ratios, key-metrics, income-statement, analyst-estimates.
- Quarterly period restricted (402) for ratios/key-metrics — annual only.
- Restricted (402/404): `historical_eps`, `price_target`, `estimates.historical`, `earning-surprises`, `social-sentiments`, per-symbol `insider-trading`.

### Direct FMP endpoint usage (all in `lib/openbb.py`)

| Endpoint | Path | Used in | Notes |
|---|---|---|---|
| Company profile | `profile?symbol=X` | `get_fundamentals():948` | name, sector, industry, CEO, employees |
| Key metrics (annual) | `key-metrics?symbol=X&limit=N` | `get_fundamentals():954` (limit=1), `get_valuation_history():1038` (limit=5), `get_earnings():?`, `get_analyst_coverage():?` | annual only |
| Ratios (annual) | `ratios?symbol=X&limit=5` | `get_valuation_history():1034` | annual only |
| Income statement | `income-statement?symbol=X&limit=5` | `get_earnings():1115` | annual only |
| Analyst estimates | `analyst-estimates?symbol=X&limit=5` | `get_earnings():1135`, `get_analyst_coverage():1234,1348` | annual only |
| Price-target summary | `price-target-summary?symbol=X` | `get_analyst_coverage():1212,1331` | |

### Functions (the higher-level operations exposed to consumers)

| Function | Sources | Used by |
|---|---|---|
| `get_fundamentals(symbol)` `:920` | FMP-direct: profile + key-metrics | `securities.py:223` |
| `get_valuation_history(symbol)` `:1004` | FMP-direct: ratios + key-metrics | `securities.py:271` |
| `get_earnings(symbol)` `:1086` | FMP-direct: income-statement + analyst-estimates | `securities.py:239` |
| `get_analyst_coverage(symbol)` `:1171` AND `:1272` | FMP-direct: price-target-summary + analyst-estimates | `securities.py:255` (second def wins) |

**Quality flag:** `get_analyst_coverage` is defined twice (lines 1171 and 1272). The second definition silently shadows the first. This is a latent bug regardless of this plan — flag for cleanup during Phase 1.

---

## Source 3 — yfinance

Used **only** in `lib/etf_engine.py` for ETF metadata. Completely independent of OpenBB/FMP — it talks directly to Yahoo's public endpoints.

| Call | Where | What |
|---|---|---|
| `yf.Ticker(symbol)` `:206` | `fetch_etf_row()` | metadata / `.info` (expense ratio, AUM, category, etc.) |
| `yf.Ticker(symbol).history(...)` `:206-238` | `fetch_etf_row()` | historical OHLCV for SMA/EMA/ATR/RRS/A-B-C rating computation |
| `yf.Ticker(symbol).get_funds_data().top_holdings` `:274` | `fetch_etf_holdings_sync()` | top-10 ETF holdings (yfinance is the only source we have for this) |

Consumer of `etf_engine.py`:
- `app/routes/etf.py:14` — exposes `/api/etf` SSE stream and refresh
- `app/lib/agent/builtin_tools.py:435` — `fetch_etf_holdings_sync` for the agent's ETF-holdings tool

ETF cache table is separate from quote cache: `lib/market_cache.py:309-422` (`save/get_etf_snapshot`, `save/get_etf_holdings`).

**Important:** yfinance is the **only** source we use for ETF holdings. There is no FMP ETF-holdings endpoint on our plan. Any "fallback" for ETF holdings means accepting fewer fields, not switching sources.

---

## Source 4 — SEC EDGAR

Direct REST to two SEC hosts. Used **only** for insider-trading via Form 4 filings (the FMP per-symbol insider endpoint is restricted on our plan). All in `lib/openbb.py`.

| Endpoint | URL | Where |
|---|---|---|
| Ticker → CIK lookup | `https://www.sec.gov/files/company_tickers.json` | `_get_cik():713` (cached in-memory `_CIK_CACHE`) |
| Filings list per CIK | `https://data.sec.gov/submissions/CIK{cik}.json` | `_fetch_insider_trades_from_edgar():738` |
| Form 4 XML | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{file}` | `_fetch_insider_trades_from_edgar():774` |

- `get_insider_trading(symbol)` `:654` — public API. Cache hits return early (24h TTL via fundamentals cache); cache misses fetch and parse Form 4 XML via `_parse_form4_xml`.
- Used by `securities.py:188`.

---

## Source 5 — FMP MCP server (agent-only)

Not a data source per se — a **subprocess** running an external Node.js MCP server (`financial-modeling-prep-mcp-server`) that exposes FMP endpoints as MCP tools. Lifecycle managed by `lib/fmp_mcp.py`. Consumed by:

- `app/main.py:91` — start at boot
- `app/lib/agent/harness.py:23,108,114` — list/call tools as part of the agent's tool pool
- `app/lib/agent/tools.py:384` — legacy router (probably dead-ish, see below)

The plan deletes this in Phase 1, replacing it with `lib/mcp/builtins/fmp.py` — our own in-process MCP wrapper backed by `lib/providers/fmp.py`. Same FMP key, different process boundary, no Node.js dependency.

---

## Caches (independent of source)

DuckDB at `~/.nirvana/market_data.duckdb` via `lib/market_cache.py`:

| Cache | TTL | Functions |
|---|---|---|
| Quotes (`daily_quotes`) | 15 min | `get_cached_quote`, `cache_quote`, `get_quote_fetched_at` |
| History (`daily_prices`) | (no TTL — always fresh once written, append per-symbol per-day) | `get_cached_history`, `cache_history` |
| Fundamentals | 24h | `get_cached_fundamentals`, `cache_fundamentals`, `get_fundamentals_fetched_at` |
| ETF snapshot/holdings | (snapshot replaced on refresh; holdings read-through) | `save/get_etf_snapshot`, `save/get_etf_holdings` |

The cache layer is **source-agnostic** — it stores whatever the orchestrator gives it. This is good news for the provider extraction: we don't need to touch `market_cache.py`. The fallback orchestrator (`lib/market_data.py`) will sit between consumers and providers, with cache-check happening before provider invocation (current pattern in `openbb.py` already).

---

## Per-file consumer map

This is the inverse of the function tables — by file, what data sources reach it.

### App routes

| File | OpenBB | FMP-direct | yfinance | SEC EDGAR | Notes |
|---|---|---|---|---|---|
| `routes/securities.py` | ✓ via openbb.py | ✓ via openbb.py | — | ✓ via openbb.py | Imports 11 functions from `app.lib.openbb`. Largest single consumer. |
| `routes/market.py` | ✓ via openbb.py | — | — | — | `get_market_movers`, `get_calendar_events` |
| `routes/etf.py` | — | — | ✓ via etf_engine | — | Delegates entirely to `etf_engine.py` + `market_cache.py` |
| `routes/watchlists.py` | — | — | — | — | **Pure CRUD.** No market data. (Plan was wrong on this.) |
| `routes/portfolio.py` | — | — | — | — | **Pure CRUD + CSV import.** No market data. (Plan was wrong on this.) |
| `routes/chat.py` | — | — | — | — | Streams agent responses. |
| `routes/skills.py`, `routes/auth.py`, `routes/settings.py` | — | — | — | — | |

### App lib

| File | OpenBB | FMP-direct | yfinance | SEC EDGAR | Notes |
|---|---|---|---|---|---|
| `lib/openbb.py` | ✓ | ✓ | — | ✓ | The current "everything" file. 1381 lines. |
| `lib/etf_engine.py` | — | — | ✓ | — | Independent yfinance path |
| `lib/market_cache.py` | — | — | — | — | DuckDB cache only |
| `lib/scheduler.py` | ✓ via openbb.py | — | — | — | Background quote + 12mo history refresh |
| `lib/fmp_mcp.py` | — | — | — | — | Subprocess manager only — no HTTP client |

### Agent

| File | OpenBB | FMP-direct | yfinance | SEC EDGAR | FMP MCP | Notes |
|---|---|---|---|---|---|---|
| `lib/agent/harness.py` | — | — | — | — | ✓ | `fmp_mcp.get_tools/call_tool` |
| `lib/agent/builtin_tools.py` | ✓ via openbb.py | — | ✓ via etf_engine | — | — | get_quote/history/ma_200 + ETF holdings + `obb.equity.search` inline |
| `lib/agent/tools.py` | ✓ via openbb.py | — | — | — | ✓ via fmp_mcp | **Mostly dead** — only `TOOL_DEFINITIONS` list is imported by `builtin_tools.py:620`. The handler class `ToolExecutor` and its market-data calls aren't wired into the new harness. |

---

## Dead-ish code findings (incidental to audit, not blocking Phase 1)

1. **`agent/tools.py` is essentially superseded.** `builtin_tools.py` is the active handler set. `tools.py` is referenced only for `TOOL_DEFINITIONS` (the schema dictionaries) and by `tests/test_query_market_data.py`. Recommend: extract `TOOL_DEFINITIONS` into a small `tool_definitions.py`, delete the rest of `tools.py`, retire that test or rewrite it against `builtin_tools`. Out of scope for Phase 1; flag for follow-up.

2. **Duplicate `get_analyst_coverage` definition** in `openbb.py:1171` and `:1272`. Second wins silently. Delete the first during Phase 1 extraction.

3. **`backend/test_ratios.py`** at the repo root imports `get_financial_ratios` which is not defined anywhere in `openbb.py` — it's a stale top-level dev script. Recommend delete.

---

## Implications for `2026-04-23-agent-workspace.md` Phase 1

### Provider extraction (lib/providers/)

Three providers, mapped from the audit:

**`lib/providers/fmp.py`** — implements Quote, History, Performance, Estimates, Discovery (movers), Calendar, Fundamentals, Earnings, AnalystCoverage, ValuationHistory, Search.

Internal split inside `fmp.py`:
- A thin direct-REST helper (`_get(path, params)`) — moved from `openbb.py:_fmp_get`. Used for: profile, key-metrics, ratios, income-statement, analyst-estimates, price-target-summary.
- An OpenBB-SDK helper (`_obb_call(...)`) — wraps `obb.equity.*` calls. Used for: quote, historical, performance, estimates.consensus, discovery, calendar, search.
- The `OpenBB SDK` dependency stays in this file. We do not eliminate OpenBB — we just stop pretending it's a separate "source."

**`lib/providers/yfinance.py`** — implements:
- ETF metadata (`Ticker.info` → expense ratio, AUM, category, etc.) — extracted from `etf_engine.fetch_etf_row`.
- ETF holdings (`Ticker.get_funds_data().top_holdings`) — extracted from `etf_engine.fetch_etf_holdings_sync`.
- Optionally: stock Quote + History as a fallback for FMP. Worth doing because it's cheap.

`etf_engine.py` keeps the indicator math (SMA/EMA/ATR/RRS/A-B-C/RRS) — that's not a data-source concern.

**`lib/providers/sec_edgar.py`** — implements Filings (Form 4 list per CIK) + the CIK-lookup helper. Extracted from `openbb.py:706-865`. The Form 4 XML parsing (`_parse_form4_xml`) stays bundled with the provider.

### Fallback chain implications

The plan's default chain `[fmp, yfinance, sec_edgar]` doesn't make literal sense for every operation:

| Op | Real chain |
|---|---|
| Quote | `[fmp, yfinance]` — sec_edgar has no quote |
| History | `[fmp, yfinance]` |
| Fundamentals | `[fmp]` — yfinance fundamentals are wildly different shape; not worth a fallback yet |
| Filings (insider) | `[sec_edgar]` — only source |
| ETF metadata | `[yfinance]` — only source |
| ETF holdings | `[yfinance]` — only source |
| News | `[fmp]` — only built-in we'll wire today |
| Calendar (earnings/dividends) | `[fmp]` |
| Movers | `[fmp]` |
| Search | `[fmp]` (via OpenBB) |

So the chain UI surfaces in Settings > Providers should be **per-operation**, with the common ops showing a real choice (Quote/History) and the rest showing a single-item chain that is informational only. Plan already says "drag-to-reorder per operation" — this audit just confirms which ops have real options.

### Rewire targets — corrected list

Phase 1's "rewire one consumer at a time" sequence becomes:

1. **`routes/securities.py`** (highest visibility — symbol pages)
2. **`routes/market.py`** (movers + calendar)
3. **`lib/scheduler.py`** (background refresh)
4. **`lib/agent/builtin_tools.py`** (agent read path — important for Phase 3)
5. **`lib/agent/tools.py`** — touch only `TOOL_DEFINITIONS` if needed; the handler class is dead

Plus updating the imports in tests that pin to `app.lib.openbb` symbols (the failing test surface gives us our smoke check).

### What we don't touch in Phase 1

- `lib/etf_engine.py` math functions — pure math, source-agnostic, stay put.
- `lib/market_cache.py` — orchestrator calls cache before/after providers; cache code unchanged.
- `routes/watchlists.py`, `routes/portfolio.py` — no openbb imports; nothing to rewire.
- `lib/openbb.py` itself stays as a registered provider until the *last* commit of Phase 1, then deleted (or thinned to re-exports for backward compat with stale tests).

---

## Open questions surfaced by audit (not blocking Phase 1 start)

1. **Should we remove the OpenBB SDK dependency entirely** during this work, since we only use it as a fancy FMP wrapper? Pro: drops a heavy dependency. Con: more work — we'd need to reimplement parsing for quote/historical/performance/estimates/discovery/calendar/search using direct FMP REST. Recommendation: keep OpenBB for now (it's parsing scaffolding), revisit in v2 once `lib/providers/fmp.py` is shaped and we can see how thin the OpenBB layer really is.

2. **Should yfinance be elevated to a real second-source for stock quote + history**, or stay ETF-only? The provider plan implies "yes, second-source for everything." This audit confirms it's feasible but adds work to Phase 1. Recommendation: ship `yfinance` as ETF-only in Phase 1 (matches today's reality), add `Quote`/`History` impls in a Phase 1.5 follow-up after orchestrator + chain UI land. The orchestrator design supports this — empty `[fmp, yfinance]` chain still works with only `fmp` registered for Quote.

3. **Tavily** is listed in the plan as a built-in MCP for web search. The audit found **zero existing Tavily code in the codebase.** It is a net-new dependency for the MCP wrap. Confirm we want to ship a built-in MCP for it in Phase 1, or push to a later phase.

---

## Recommended Phase 1 sequence (revised)

Pre-step (not in plan): **fix the duplicate `get_analyst_coverage` definition** during the FMP extraction — single fix, can't easily forget.

**Batch 1 (foundational, no rewiring)**
1. `lib/providers/base.py` — Protocol contracts (Quote, History, Fundamentals, News, Filings, Movers, Calendar, Search, ETFMeta, ETFHoldings) + empty-result heuristics from plan.
2. `lib/providers/registry.py` — registry skeleton + `~/.nirvana/config.json` `provider_chain` accessor.
3. `lib/market_data.py` — fallback orchestrator with structured logging (`{provider, op, symbol, reason, latency_ms}`); accepts the registry + cache hooks.
4. `tests/test_providers_fallback.py` — orchestrator unit tests against fakes (error trigger AND empty trigger).

**Batch 2 (real provider impls)**
5. `lib/providers/fmp.py` — combined OpenBB-FMP + direct-FMP-REST. Move `_fmp_get` and the `obb.equity.*` parsing wrappers in. Fix the duplicate analyst-coverage def while extracting.
6. `lib/providers/yfinance.py` — ETF metadata + ETF holdings. Stock Quote/History deferred to Phase 1.5.
7. `lib/providers/sec_edgar.py` — Filings + CIK helper + Form 4 parser.
8. Tests: `test_provider_fmp.py`, `test_provider_yfinance.py`, `test_provider_sec_edgar.py` — keep them light (most provider behavior is integration; these test contract conformance + parsing).

**Batch 3 (consumer rewiring, one at a time)**
9. Rewire `routes/securities.py` to call `market_data.py`. Smoke: hit `/api/securities/{symbol}/quote` etc.
10. Rewire `routes/market.py`. Smoke: `/api/market/movers`, `/api/market/calendar`.
11. Rewire `lib/scheduler.py`. Smoke: backend boot logs show refresh tick succeeded.
12. Rewire `lib/agent/builtin_tools.py`. Smoke: agent get_quote/get_history tool calls return data.

**Batch 4 (MCP subsystem + cutover)**
13. `lib/mcp/registry.py` + `stdio_transport.py` + `client.py`.
14. `lib/mcp/builtins/{fmp,yfinance,sec_edgar,tavily}.py` — wrap the providers as MCP servers (in-process, not subprocesses).
15. Update `harness.py` to discover MCP tools via the new registry instead of `fmp_mcp.fmp_mcp`.
16. Delete `lib/fmp_mcp.py` (the Node.js subprocess manager).
17. Trim or delete `lib/openbb.py` — keep as thin shim that re-exports from `lib/providers/fmp.py` if test surface still depends on it; otherwise delete.

This matches the plan's "land orchestrator first, rewire one-at-a-time, delete openbb last" risk strategy with the correct file targets.

---

**Sign-off:** With these corrections noted, the agent-workspace plan's Phase 1 strategy is sound and ready to execute. The corrections above should be folded back into `2026-04-23-agent-workspace.md` once Phase 1 lands so the plan stays the source of truth for future readers.

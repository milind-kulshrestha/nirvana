# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Native desktop investment-research workspace with live market data and an AI agent that runs analytics, edits app state, and pins artifacts. The agent is the primary interface; pages (Watchlists, Portfolio, ETF, Discover) are dashboards the agent can read from and write to.

**Stack**
- Backend: FastAPI + SQLAlchemy + SQLite (desktop) / PostgreSQL (cloud)
- Frontend: React 19 + Vite + TailwindCSS + shadcn/ui + Zustand + react-router v7
- Desktop: Tauri v2 (Rust + WebView) with Python sidecar (`python-core/server.py`)
- Market data: yfinance (quotes/history/fundamentals/earnings) + SEC EDGAR (Form 4 insider trades) + DuckDB cache, orchestrated by `app/lib/market_data.py`
- AI Agent: LiteLLM (multi-provider) — default `anthropic/claude-sonnet-4-6`, Anthropic / OpenAI / Google / Groq supported (see `app/lib/agent/models.py`)
- Agent tooling: builtin tools (Phase 3 will add file-based MCP servers)
- Background: APScheduler for market-data refresh

## Quick Start

### Desktop Mode (default)
```bash
cd frontend && npx tauri dev          # Tauri auto-spawns the Python sidecar

# Or run backend + frontend separately for hot reload:
SINGLE_USER_MODE=true uvicorn app.main:app --port 6900 --reload   # backend
cd frontend && npm run dev                                        # frontend
```

### Cloud / Web Mode (Postgres)
```bash
docker-compose up -d
docker-compose exec backend alembic upgrade head
cd frontend && npm run dev   # http://localhost:5173, API docs at :8000/docs
```

## Common Commands

### Backend (run from `backend/`)
```bash
SINGLE_USER_MODE=true uvicorn app.main:app --port 6900   # SQLite, no migrations, no auth
pytest                                                    # full test suite
pytest tests/test_harness_litellm.py                      # single file
pytest tests/test_compaction.py::test_name -v             # single test
pytest -k "harness"                                       # by keyword

# Cloud-mode only:
docker-compose exec backend alembic upgrade head
alembic revision --autogenerate -m "msg"
docker-compose exec db psql -U user -d watchlist
```

### Frontend & Desktop (run from `frontend/`)
```bash
npm run dev              # Vite (web) on :5173
npx tauri dev            # Desktop dev (auto-starts sidecar)
npx tauri build          # Build .app/.dmg/.exe
npm run build            # Web production build
npm run lint             # ESLint
npx vitest               # Run frontend tests (watch)
npx vitest run           # Run once
npx vitest run src/stores/chatStore.test.js   # Single file
```

## Architecture

### Two run modes (single source of truth: `app/config.py` + `app/database.py`)
- **`SINGLE_USER_MODE=true`** → SQLite at `~/.nirvana/nirvana.db` (auto-created via `init_db()` on startup, WAL + FK pragmas), default user `local@nirvana.app`, `get_current_user` dependency bypasses session check.
- **`SINGLE_USER_MODE=false`** → PostgreSQL via `DATABASE_URL`, Alembic migrations, session cookies (itsdangerous + bcrypt) via `app/lib/auth.py`.
- Code paths must work in both modes — gate any SQLite-only logic on `settings.is_sqlite`.

### Config resolution order
`app/config.py` is property-based. Lookup is: **env var → `~/.nirvana/config.json` (via `config_manager`) → default**. API keys (Anthropic, OpenAI, Google, Groq) follow this rule. Never hardcode keys; never call `get_config()` — use `config_manager.get(key, default)`.

### Startup sequence (`app/main.py`)
1. `init_database()` — auto-create tables in SQLite mode
2. `start_scheduler()` — APScheduler background refresh (quotes during market hours, end-of-day history snapshot)

Routers mounted under `/api/{auth,watchlists,securities,chat,skills,files,settings,etf,portfolio}`. `/api/files` backs the agent workspace's file-backed skill tool (PR #11); market data is exposed via `/api/securities`, not a separate `/api/market` prefix.

### AI Agent (`app/lib/agent/`)
Ported from Dexter; this is the most architecturally dense area of the codebase. Read `docs/Harness/index.md` and `docs/Harness/concepts/design-primitives.md` before changing it.

Key modules:
- `harness.py` — `InvestmentAgent` class; orchestrates the LiteLLM streaming loop, tool execution, compaction, and persistence.
- `scratchpad.py` — Append-only JSONL log per conversation at `~/.nirvana/scratchpad/conv_{id}.jsonl`. Replays on init for crash recovery. The scratchpad — not the message list — is the agent's working memory.
- `compaction.py` — Tiered context compaction (Tier 1: clear oldest tool results, Tier 2: aggressive). Triggered when token estimate exceeds threshold.
- `permissions.py` — Typed `Allow | Ask | Deny` decisions resolved per tool invocation. User overrides live in `config.json` under `"permissions"`.
- `tool_protocol.py`, `tool_registry.py`, `tool_executor.py`, `tool_adapter.py` — Tool abstraction; converts between Anthropic and OpenAI tool-call formats so LiteLLM can route to any provider.
- `builtin_tools.py` — Watchlist/quote/history/memory/pending-action handlers (in-process).
- `breaker_box.py`, `circuit_breaker.py` — Per-tool failure circuit breakers.
- `market_envelope.py` — Wraps market-data tool results with provenance, TTL, and `fetched_at` metadata so the agent can reason about staleness.
- `session_memory.py` — Per-conversation distilled memory (separate from `MemoryFact` long-term store).
- `state_log.py`, `state_patch.py` — Audit log + diff for any state-mutating action (writes to `StateLog` model).
- `skills.py` + `app/models/skill.py` — User-defined skill prompts loaded into context.
- `prompts.py` — Layered system prompt builder (system layer + session layer + iteration layer).

Active design plans live in `docs/plans/2026-04-*` (harness redesign, primitive adoption phases 1–4, agent workspace).

### Database schema
```
User ──< Watchlist ──< WatchlistItem
User ──< Conversation ──< Message
User ──< MemoryFact         (long-term agent memory; can scope to Conversation)
User ──< PendingAction      (Ask-permission queue; resolved via /api/chat/actions/{id}/{confirm,reject})
User ──< Skill              (user-authored skill prompts)
User ──< StateLog           (before/after audit for mutations)
PortfolioPosition           (composite PK: account_number + symbol; CSV import target)
EtfCustomSymbol             (user-pinned ETF symbols)
```
CASCADE deletes throughout. Conversation has `session_memory: JSON` for in-conversation distilled state.

Storage locations:
- SQLite: `~/.nirvana/nirvana.db`
- DuckDB market cache: `~/.nirvana/market_data.duckdb`
- Scratchpads: `~/.nirvana/scratchpad/conv_*.jsonl`
- Config: `~/.nirvana/config.json`

### Market data (`app/lib/market_data.py`, `app/lib/providers/`, `app/lib/market_cache.py`)
- Single entry point: `app/lib/market_data.py` exposes `get_quote / get_history / get_ohlcv / get_ma_200 / get_performance / get_fundamentals / get_earnings / get_insider_trading`. Each returns an envelope `{data, meta}` (see `app/lib/agent/market_envelope.py`).
- Providers (`app/lib/providers/`): `YFinanceProvider` (Quote/History/Fundamentals), `SECEdgarProvider` (Filings — Form 4 insider trades). Each conforms to a `@runtime_checkable` Protocol in `base.py`.
- Provider chains live in `~/.nirvana/config.json` under `provider_chain: {<op>: [<provider>, ...]}`. Defaults are 1-deep (yfinance for everything except `insider_trading` → sec_edgar).
- Envelope wrapping is the **single point of truth**: `lib/market_data.py` wraps every successful and failed call. Routes and agent tools never call `wrap_market_result` to wrap raw provider data — they only consume already-wrapped envelopes (or compose them).
- DuckDB cache TTLs: quotes 15 min, fundamentals 24 h.
- Real-time pricing is deferred to a future broker-API effort (IBKR + Zerodha Kite). Yahoo quotes are 15-min delayed for US equities — the envelope's `is_stale` flag surfaces this.

### Frontend layout
Protected routes render inside `pages/Workspace.jsx` — a thin shell wrapping `LeftSidebar`, an `<Outlet />` for the active route, and `CommandPalette` (see `App.jsx`'s `AuthenticatedApp`). The older `components/layout/AppShell.jsx` (which composed `LeftSidebar` + `TopBar` + `RightRail` + `ComposeBar`) still exists in-tree but is no longer mounted; the new Workspace shell is the canonical shell as of the `feature/agent-workspace-shell` branch.

Routes (defined in `App.jsx`):
- `/` → `AgentHub` (default landing — agent chat + canvas)
- `/watchlists`, `/watchlists/:id`, `/portfolio`, `/etf`, `/discover`, `/settings`, `/login`

The agent chat **canvas** (`components/canvas/`) renders streamed assistant output as typed blocks (`MessageBlock`, `NoteBlock`, etc.) — not a traditional chat transcript.

#### High-impact stores (change carefully — see import counts in `.codesight/CODESIGHT.md`)
- `stores/chatStore.js` — agent conversation state (13 importers)
- `stores/aiContextStore.js` — context chips / "send to AI" payloads (5 importers)
- `stores/canvasStore.js` — canvas blocks
- `stores/etfStore.js`, `stores/portfolioStore.js`, `stores/layoutStore.js`, `stores/authStore.js`
- `config.js` — `API_BASE` etc. (16 importers)

#### Component-to-AI bridge
`hooks/useAISerializable.js` + `components/SendToAIButton.jsx` let any component register a snapshot serializer; users click "send to AI" to push that snapshot into `aiContextStore`, where the agent picks it up as context.

## Important Files

**Backend**
- `app/main.py` — router mounting + 2 startup hooks (DB init, scheduler)
- `app/config.py` — env/config.json/default resolution
- `app/database.py` — SQLite WAL + auto-create-tables
- `app/lib/agent/` — see "AI Agent" above
- `app/lib/market_data.py`, `app/lib/providers/`, `app/lib/market_cache.py` — market-data orchestrator, provider Protocols + implementations, DuckDB cache
- `app/lib/scheduler.py` — APScheduler jobs
- `app/lib/config_manager.py` — `~/.nirvana/config.json` accessor
- `app/services/chat_service.py`, `app/services/action_executor.py` — chat orchestration + pending-action resolution

**Frontend**
- `src/App.jsx` — router + startup health check + onboarding gate
- `src/pages/Workspace.jsx` — active authenticated shell (LeftSidebar + Outlet + CommandPalette)
- `src/components/layout/AppShell.jsx` — legacy shell (no longer mounted; kept for reference)
- `src/components/canvas/CanvasStream.jsx` — streamed agent output renderer
- `src/stores/chatStore.js`, `src/stores/aiContextStore.js`

**Desktop / Sidecar**
- `frontend/src-tauri/src/lib.rs` — sidecar lifecycle
- `frontend/src-tauri/tauri.conf.json` — window/shell scope/updater
- `python-core/server.py` — sidecar wrapper

## Documentation

- **Harness wiki:** `docs/Harness/index.md` (concepts + per-entity design — read before touching `app/lib/agent/`)
- **Active plans:** `docs/plans/` — design + implementation docs for in-flight features (current focus: agent workspace, historical valuation metrics, harness phase-4 context scaling)
- **Architecture:** `docs/reference/architecture/{backend,frontend,desktop,database,ai-agent}.md`
- **Codesight map:** `.codesight/CODESIGHT.md` — full route table, schema, components, dependency graph (regenerate with `codesight` after large changes)
- **Status & changelog:** `docs/project/{status,changelog}.md`

## Conventions

- New backend tools belong in `app/lib/agent/builtin_tools.py` registered via `build_builtin_registry()`. Tools call `app.lib.market_data.*` and consume the envelope it returns — they don't call `wrap_market_result` on raw provider data themselves (single-point invariant).
- Mutations (anything writing to the DB on the user's behalf) should go through the permission pipeline and emit a `StateLog` entry. If the action is destructive or reaches outside the app, classify the tool as requiring `Ask`.
- Frontend tests use Vitest with `happy-dom`; backend tests use pytest with SQLite (no Docker required). Test files live next to the code (`*.test.js` for stores, `backend/tests/test_*.py`).
- Path alias `@/` resolves to `frontend/src/` (configured in `vite.config.js`).

- **Preserve functionality — never drop a feature without asking.** When redesigning, restyling, or refactoring (especially UI), keep existing behavior
  intact. Do not replace working features with placeholders/stubs (e.g. swapping a real OHLC chart or a Fundamentals/Earnings/Insiders tab for "ask the
  agent" text), and do not silently delete data wiring, tabs, routes, or props. If a redesign seems to require removing or degrading something, STOP and
  ask the user first — list what would be lost and confirm before proceeding. A restyle should change look-and-feel, not capability.
  - **Honor the theme system.** Style with the shadcn semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`,
  `border-border`, `text-primary`, `text-success`, `text-destructive`, `text-warning`, etc.) so components flip correctly under the `.dark` class. Do not
  hardcode light hex/`gray-*` values or off-palette accent colors (the app accent is Apple-blue `primary`, not amber). For canvas/SVG libraries that need
  concrete colors (e.g. `lightweight-charts`), resolve them from CSS vars at render time.
  


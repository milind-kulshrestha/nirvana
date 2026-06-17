# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Context Map (read first)

`.codesight/` is the auto-generated source of truth for structure. Read these before exploring:

| File | Contains |
|------|----------|
| `.codesight/CODESIGHT.md` | Full route table, schema, components, libs, config, middleware, dependency graph |
| `.codesight/routes.md` | All 61 API routes with methods, paths, tags |
| `.codesight/schema.md` | All 11 DB models with fields, types, relations |
| `.codesight/components.md` | All 58 UI components with props |
| `.codesight/graph.md` | Import dependency graph + high-impact files |
| `.codesight/config.md` | Environment variables |

Also read `.codesight/wiki/index.md` for topic-specific navigation (auth, chat, database, etc.).

## Project Overview

Native desktop investment-research workspace with live market data and an AI agent that runs analytics, edits app state, and pins artifacts. The agent is the primary interface; pages (Watchlists, Portfolio, ETF, Discover) are dashboards the agent can read from and write to.

**Stack:** FastAPI + SQLAlchemy + SQLite/PostgreSQL · React 19 + Vite + TailwindCSS + shadcn/ui + Zustand · Tauri v2 (Python sidecar) · LiteLLM (multi-provider, default `anthropic/claude-sonnet-4-6`) · yfinance + SEC EDGAR + DuckDB cache · APScheduler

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

### Run modes (`app/config.py` + `app/database.py`)
- **`SINGLE_USER_MODE=true`** → SQLite at `~/.nirvana/nirvana.db`, auto-created, WAL + FK pragmas, default user `local@nirvana.app`.
- **`SINGLE_USER_MODE=false`** → PostgreSQL via `DATABASE_URL`, Alembic migrations, session cookies.
- Code paths must work in both modes — gate SQLite-only logic on `settings.is_sqlite`.

### Config resolution
`app/config.py`: **env var → `~/.nirvana/config.json` (via `config_manager`) → default**. Never hardcode keys; use `config_manager.get(key, default)`.

### AI Agent (`app/lib/agent/`)
Most architecturally dense area. Read `docs/Harness/index.md` before changing.

Key invariants:
- `harness.py` orchestrates the LiteLLM streaming loop, tool execution, compaction, persistence.
- **Scratchpad** (`~/.nirvana/scratchpad/conv_{id}.jsonl`) is the agent's working memory, not the message list.
- **Envelope wrapping** is single-point: `lib/market_data.py` wraps all provider calls. Agent tools/routes consume envelopes — never call `wrap_market_result` themselves.
- **Permissions**: `Allow | Ask | Deny` per tool. Destructive tools require `Ask`.
- **Compaction**: tiered (Tier 1: clear oldest tool results, Tier 2: aggressive) on token threshold.

### Storage locations
`~/.nirvana/nirvana.db` · `~/.nirvana/market_data.duckdb` · `~/.nirvana/scratchpad/` · `~/.nirvana/config.json`

### Frontend
- Shell: `pages/Workspace.jsx` (LeftSidebar + Outlet + CommandPalette)
- Routes: `/` → AgentHub, `/watchlists`, `/portfolio`, `/etf`, `/discover`, `/settings`
- Canvas (`components/canvas/`): streamed agent output as typed blocks, not chat transcript
- High-impact stores: see `.codesight/graph.md` for import counts

## Key Entry Points

- `app/main.py` — router mounting + startup hooks (DB init, scheduler)
- `app/lib/agent/` — agent harness (see Architecture above)
- `app/lib/market_data.py` — market-data orchestrator (single entry point for all providers)
- `app/services/chat_service.py` — chat orchestration + pending-action resolution
- `src/App.jsx` — router + onboarding gate
- `src/pages/Workspace.jsx` — authenticated shell
- `src/stores/chatStore.js` — agent conversation state (13 importers)
- `frontend/src-tauri/` — desktop shell + sidecar lifecycle

For the full file/component/library inventory, see `.codesight/CODESIGHT.md`.

## Documentation

- **Agent harness:** `docs/Harness/index.md` — read before touching `app/lib/agent/`
- **Active plans:** `docs/plans/`
- **Design guide:** `docs/design/DESIGN_GUIDE.md`

## Conventions

- **New tools** → `app/lib/agent/builtin_tools.py` via `build_builtin_registry()`. Tools consume envelopes from `market_data.*` — never call `wrap_market_result` directly.
- **Mutations** → permission pipeline + `StateLog` entry. Destructive/external actions require `Ask`.
- **Tests** → Vitest + `happy-dom` (frontend, `*.test.js`); pytest + SQLite (backend, `backend/tests/test_*.py`). No Docker required.
- **Path alias** → `@/` = `frontend/src/` (vite.config.js).

### Hard rules

- **Never drop features without asking.** Restyle = change look, not capability. If a redesign would remove/degrade something, STOP and list what would be lost.
- **Honor the theme system.** Use shadcn semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`, `border-border`, `text-primary`, `text-success`, `text-destructive`). No hardcoded hex/gray values. For canvas/SVG libs needing concrete colors, resolve from CSS vars at render time. App accent is Apple-blue `primary`, not amber.

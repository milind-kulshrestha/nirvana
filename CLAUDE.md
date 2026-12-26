# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Context Map (read first)

`.codesight/` is the auto-generated source of truth for structure. Read these before exploring:

| File | Contains |
|------|----------|
| `.codesight/CODESIGHT.md` | Full route table, schema, components, libs, config, middleware, dependency graph |
| `.codesight/routes.md` | All 75 API routes with methods, paths, tags |
| `.codesight/schema.md` | All 17 DB models with fields, types, relations |
| `.codesight/components.md` | All 94 UI components with props |
| `.codesight/graph.md` | Import dependency graph + high-impact files |
| `.codesight/config.md` | Environment variables |

Also read `.codesight/wiki/index.md` for topic-specific navigation (auth, chat, database, etc.).

## Workflow — the loop (run `/flow`)

Every change rides one loop. When you're unsure what to do next, run `/flow`: it
tracks the current stage in `.nirvana-flow.json` and names the single next
action. The SessionStart banner surfaces the active stage at the top of every
session, so the workflow stays in view even after a `/clear`.

```
use the app
  → /flow start   intake — analyze logs (human Issue Log + agent turn logs)
  → grill         deep interview on ONE item; never file from a raw note
  → file          grounded GitHub issue, under an epic when it's multi-part
  → build         branch + TDD: failing regression test → green → refactor
  → review        diff vs the issue's acceptance criteria
  → /ship         tests green + issue linked → PR → merge → /flow done
```

Don't skip the grill: a terse log line or one-liner is an input to a
conversation, not an issue body. Intake + grilling live in the
`analyzing-human-logs` / `analyzing-agent-logs` skills; they ground every claim
in `path:line` and stop for your approval before creating anything
outward-facing. `/flow` is the conductor — it routes to these skills, never
reimplements them.

`/flow` drives **one** item through the loop with human gates at every stage.
Its throughput sibling, `/loop`, drains the **open-issue backlog** instead: it
fans work out across a capped swarm of background agents (3 at a time), each
isolated in its own git worktree, and takes every open issue to a **draft** PR
in one session. `/loop` is autonomous — no per-item stops — but PRs are drafts
only, so nothing merges without you; it surfaces a batch summary at the end. Use
`/flow` for careful single-item work, `/loop` to clear a backlog. The two share
the issue tracker + git and de-dupe against each other (`/loop` skips any issue
that already has a branch or open PR). State lives in `.nirvana-loop.json`; the
SessionStart banner shows the swarm dashboard.

The middle sibling, `/factory <epic#>`, drains **one epic's child issues**:
two human gates — approve the brief, then the full test suite green — and
after that an autonomous swarm (3 background agents, pre-created worktrees)
takes every child to a **draft** PR and prints a batch summary. Use it when an
epic is grilled and ready to build as one batch. State lives in
`.nirvana-factory.json`; same de-dupe rules against `/flow` and `/loop`.

## Project Overview

Native desktop investment-research workspace with live market data and an AI agent that runs analytics, edits app state, and pins artifacts. The agent is the primary interface; built-in surfaces (Watchlists, Portfolio, Market Radar, Calendar, Alerts, Views, Research, Workflows) are dashboards the agent can read from and write to.

**Stack:** FastAPI + SQLAlchemy + SQLite/PostgreSQL · React 19 + Vite + TailwindCSS + shadcn/ui + Zustand · Tauri v2 (Python sidecar) · LiteLLM (OpenRouter by default, `openrouter/anthropic/claude-sonnet-4.6`; direct provider keys still work) · yfinance + SEC EDGAR + FRED + DuckDB cache · APScheduler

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
- Shell: `pages/Workspace.jsx` (`LeftSidebar` + `GlobalTopNav` + `PillarSubNav` + `Outlet` + `AgentDrawer` + `CommandPalette`)
- Routes: `/` → AgentHub (Desk), `/watchlists`, `/portfolio`, `/views`, `/research`, `/alerts`, `/workflows`, `/radar`, `/calendar`, `/settings`, `/logs`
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

- **Engineering charter:** `docs/contributing/engineering-principles.md` — the
  cross-cutting principles every layer inherits (dual-mode, envelope wrapping,
  permission pipeline, config resolution, TDD, theme tokens). Read before
  writing code.
- **Contributing guides:** `docs/contributing/` — `code-style.md`,
  `testing.md`, `pull-requests.md`, and `_TEMPLATE.md` (layout for per-layer
  guides). Per-layer guides land here as the standards epic builds out:
  [`backend-and-api.md`](docs/contributing/backend-and-api.md) (#51),
  DB/migrations (#52), UI (#53), agent tools (#54), storage (#55).
- **Agent harness:** `docs/Harness/index.md` — read before touching `app/lib/agent/`
- **Active plans:** `docs/plans/`
- **Design system:** `DESIGN.md` (`Obsidian Terminal` tokens, layout, and rollout) · `docs/design/DESIGN_GUIDE.md`

## Conventions

- **New tools** → `app/lib/agent/builtin_tools/` (`market.py`, `portfolio.py`, `workspace.py`, `memory.py`) registered in `app/lib/agent/builtin_tools/registry.py` via `build_builtin_registry()`. Tools consume envelopes from `market_data.*` — never call `wrap_market_result` directly.
- **Mutations** → permission pipeline + `StateLog` entry. Destructive/external actions require `Ask`.
- **Tests** → Vitest + `happy-dom` (frontend, `*.test.js`); pytest + SQLite (backend, `backend/tests/test_*.py`). No Docker required.
- **Path alias** → `@/` = `frontend/src/` (vite.config.js).

### Development workflow

- **TDD, always.** Write a failing test first (RED), implement to pass (GREEN),
  then refactor. For a bug, the first move is a failing regression test that
  reproduces it, so the same failure class can't silently return. All tests pass
  before committing; commit each tested slice as you go so an interruption never
  loses verified work.
- **Issue-grounded fixes.** When a fix originates from a log or telemetry, open
  the code and root-cause it *before* filing or implementing. Cite `path:line`;
  do not trust a note's description of current behaviour over what the code shows.
- **One issue, one branch, one PR.** Keep the diff scoped to the linked issue;
  no "while I'm here" extras. `/ship` checks tests-green and the `Closes #N` link.
- **Doc-impact line.** Every PR body updates the docs its change affects in the
  same diff, or states `Doc impact: none — <why>`; `/ship` blocks without it.

### Editing / formatting gotchas

- The PostToolUse formatter runs `ruff format` only (no `ruff check --fix`) for
  Python, and eslint `--fix` for JS. It no longer strips just-added imports or
  f-string prefixes — unused-import / lint cleanup is a test/CI concern, not a
  save-hook concern. You can still add an import in the same edit as its first use.
- The emoji guard blocks only NET-NEW emoji introduced by an edit; pre-existing
  emoji carried through a diff are fine. Keep code and commits emoji-free anyway.
- CLAUDE.md is editable by Claude (the old hard-block hook was removed). Treat
  edits to it as high-stakes: propose the change, keep it terse, and let the user
  review it in the diff like any other file.

### Hard rules

- **Never drop features without asking.** Restyle = change look, not capability. If a redesign would remove/degrade something, STOP and list what would be lost.
- **Honor the theme system.** Use shadcn semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`, `border-border`, `text-primary`, `text-success`, `text-destructive`). No hardcoded hex/gray values. For canvas/SVG libs needing concrete colors, resolve from CSS vars at render time. App accent is Bloomberg-amber `primary` (`#f59e0b`), with dark ink on top (white text vibrates on amber).

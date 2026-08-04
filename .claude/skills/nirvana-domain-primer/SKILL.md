---
name: nirvana-domain-primer
description: Use when new to the Nirvana codebase, orienting after a context reset, or unsure how data flows from market providers to the UI — what the app is, run modes, storage locations, envelope shape, and the agent harness mental model.
---

# Nirvana Domain Primer

Native desktop investment-research workspace. The AI agent is the primary
interface; pages (Watchlists, Portfolio, ETF, Discover) are dashboards the
agent reads from and writes to. Stack: FastAPI + SQLAlchemy backend, React 19 +
Zustand + Tailwind/shadcn frontend, Tauri v2 desktop shell with a Python
sidecar, LiteLLM for the agent loop.

## The one data flow

provider (yfinance / SEC EDGAR) → `market_data.py` orchestrator (walks the
provider chain, wraps ONCE) → envelope `{"data": …, "meta": {provider,
fetched_at, ttl, error, error_class, …}}` → consumers (routes, agent tools,
scheduler) → DuckDB cache + frontend.

- Ops: quote, history, ohlcv, ma_200, performance, fundamentals, earnings,
  earnings_calendar, insider_trading (`backend/app/lib/providers/registry.py`).
- Chains are user-overridable via `provider_chain` in `~/.nirvana/config.json`.
- TTLs live at the top of `market_data.py` (quote 15 min … fundamentals 24 h)
  and drive envelope staleness.

## Run modes

- **`SINGLE_USER_MODE=true`** (default/desktop): SQLite, auto-created, no auth,
  backend on **:6900**. Frontend `API_BASE` is hardcoded
  `http://localhost:6900` (`frontend/src/config.js`).
- **Cloud**: Postgres + Alembic + session cookies via docker-compose, API on :8000.

## `~/.nirvana/` map

| Path | What |
|------|------|
| `nirvana.db` | app DB (SQLite mode) |
| `market_data.duckdb` | market-data cache |
| `config.json` | user config — second stop in config resolution |
| `scratchpad/conv_{id}.jsonl` | agent working memory, append-only |
| `logs/{conversation_id}.jsonl` | structured turn logs (`log_level`: compact/detailed) |

## Agent harness in five sentences

`app/lib/agent/harness.py` runs the LiteLLM streaming loop. Tool calls resolve
through the permission pipeline (READ auto-allow; WRITE/DESTRUCTIVE `Ask`).
Results append to the scratchpad — that JSONL, not the message list, is what
the agent "remembers". When the token estimate crosses the threshold, tiered
compaction clears the oldest tool results (Tier 1) or all but the 2 most
recent (Tier 2, `app/lib/agent/compaction.py`). The Canvas UI
(`frontend/src/components/canvas/`) renders the stream as typed blocks, not a
chat transcript; conversation state lives in `frontend/src/stores/chatStore.js`.

Read `docs/Harness/index.md` before changing any of it.

## Lookups

`.codesight/routes.md` (all API routes) · `.codesight/schema.md` (DB models) ·
`.codesight/components.md` (UI components) · `.codesight/graph.md` (high-impact
files) · `docs/contributing/engineering-principles.md` (the charter).

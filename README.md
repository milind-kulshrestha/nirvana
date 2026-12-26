<div align="center">

# Nirvana

### An agentic harness for market research.

Tools, skills, sandboxed code execution, and a living workspace wrapped around any frontier model — pointed at any market you can get data for. Local, private, programmable.

[The Stack](#the-stack) · [What the Harness Gives You](#what-the-harness-gives-you) · [Quick Start](#quick-start) · [Architecture](#architecture)

</div>

---

## The Stack

Nirvana is three layers, told as one stack.

**Runs agents.** A purpose-built harness with a typed tool registry, Allow/Ask/Deny permissions per tool, tiered context compaction for long sessions, a session-scoped scratchpad as working memory, delegated read-only subagents, and multi-provider routing via LiteLLM (OpenRouter by default; direct Anthropic, OpenAI, Google, and Groq keys supported). Agents, skills, and custom instructions live as plain markdown under `~/.nirvana/` — edit a file and the next turn reflects it.

**Runs code.** Analysis is computed, not recalled. The agent writes and runs Python in a sandboxed subprocess against cached market data in DuckDB — screens, factor studies, backtests, bespoke metrics. Useful scripts graduate into saved scripts the harness can re-run on demand or on a schedule.

**Keeps state — and learns from it.** You and the agent work on the same state: watchlists, portfolio positions, Market Radar, alerts, pinned artifacts, living views, and research notes. Results persist in a workspace rather than dying in a transcript. Because markets provide ground truth, shared state is designed to become the agent's experience buffer — cross-session memory, briefing signal outcome scoring against realized prices, and research that sharpens with use.

---

## What the Harness Gives You

### Agent Runtime
- **Composite domain tools** — batch quotes, long-history prices, fundamentals, earnings, SEC EDGAR filings and Form 4 insider trades, FRED macro series, DuckDB SQL queries, web search/fetch, plus read/write access to watchlists, alerts, calendar, and workspace views.
- **Safety and grounding** — Allow/Ask/Deny permission pipeline, pre-mutation validation rules, `StateLog` undo for mutations, circuit breakers, post-turn numeric claims verification, and inline provenance badges for unverified or stale figures.
- **Visible execution** — live streaming thinking, tool calls, delegated subagent progress, and result handles for large payloads on the canvas.

### Built-In Surfaces (`Obsidian Terminal`)
- **Agent Hub & Canvas** — streaming typed blocks (prose, tables, charts, quote cards, metric grids), Companion Inbox with snooze and outcome reviews, and a floating composer dock.
- **Watchlists Command Deck** — split-pane Ticker Tape with sparklines, breadth strip, keyboard navigation, sticky `StockInspector`, and Boards overview.
- **Portfolio** — brokerage CSV import, multi-account fuzzy filtering, allocation ribbon, and Deck/Table dual-mode view with `PositionInspector`.
- **Market Radar** — deterministic risk-on/risk-off regime composite gauge, macro pulse tiles with 30-day sparklines, 11-sector SPDR heatmap, converging briefing signals, and holdings-matched news.
- **Living Views, Research, Calendar, Alerts, Workflows** — unified searchable notes and scheduled views, earnings/macro calendar, price and breaking-news alerts, and APScheduler automation.

### Beyond Equities
Equities are the built-in reference implementation, not the ceiling. Wire a data source, skill, or macro series and the harness handles tooling, code execution, state, and scheduled briefings.

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 18+**
- An **OpenRouter API key** (default) or a direct provider key (Anthropic, OpenAI, Google, Groq)

### 1. Clone and install

```bash
git clone https://github.com/milind-kulshrestha/nirvana.git
cd nirvana

# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

### 2. Configure API keys

```bash
cd backend
cp .env.example .env
```

Set `SINGLE_USER_MODE=true` and your model key (or configure keys in the in-app onboarding wizard / Settings, persisted to `~/.nirvana/config.json`):

```env
SINGLE_USER_MODE=true
OPENROUTER_API_KEY=sk-or-...
# Optional direct providers & data keys
ANTHROPIC_API_KEY=sk-ant-...
FRED_API_KEY=...
EXA_API_KEY=...
```

### 3. Run

```bash
# Terminal 1: Backend (auto-creates SQLite DB at ~/.nirvana/nirvana.db)
cd backend
SINGLE_USER_MODE=true uvicorn app.main:app --reload --port 6900

# Terminal 2: Frontend
cd frontend
npm run dev
```

Or launch the native desktop shell (auto-spawns the Python sidecar):

```bash
cd frontend
npx tauri dev
```

---

## Architecture

- **Desktop shell:** Tauri v2 (Rust + WebView) with Python sidecar lifecycle
- **Frontend:** React 19, Vite, TailwindCSS, shadcn/ui, Zustand, TradingView Lightweight Charts (`Obsidian Terminal` design system in `DESIGN.md`)
- **Backend:** FastAPI, SQLAlchemy (SQLite in desktop mode / PostgreSQL + Alembic in cloud mode), LiteLLM, APScheduler
- **Market data & cache:** yfinance, SEC EDGAR, FRED, RSS feeds, DuckDB analytical cache with single-point envelope wrapping (`app/lib/market_data.py`)
- **Local state:** `~/.nirvana/nirvana.db`, `~/.nirvana/market_data.duckdb`, `~/.nirvana/scratchpad/`, `~/.nirvana/config.json`, plus markdown/JSON workspace files (`agents/`, `skills/`, `instructions/`, `views/`, `scripts/`)

### Project Structure

```
nirvana/
├── backend/
│   ├── app/
│   │   ├── lib/agent/       # Harness, builtin_tools package, permissions, compaction, verifier
│   │   ├── lib/briefing/    # RSS feeds, holdings matcher, convergence, signal outcomes
│   │   ├── lib/files/       # Workspace files (agents, skills, instructions, views)
│   │   ├── lib/             # Market data orchestrator, DuckDB cache, internals, alerts, scheduler
│   │   ├── models/          # SQLAlchemy models (17 models)
│   │   ├── routes/          # FastAPI routes (75 routes)
│   │   └── services/        # Chat orchestration and pending-action execution
│   └── tests/               # pytest suite (SQLite, no Docker required)
├── frontend/
│   ├── src/
│   │   ├── components/      # 94 React components (canvas, blocks, watchlists, portfolio, layout)
│   │   ├── pages/           # Workspace surfaces (AgentHub, Watchlists, Portfolio, MarketRadar, ...)
│   │   └── stores/          # Zustand stores
│   └── src-tauri/           # Tauri v2 shell
├── DESIGN.md                # Obsidian Terminal design system
└── docs/                    # Harness docs, plans, contributing guides
```

---

## Development

```bash
# Backend tests & lint
cd backend && pytest
ruff check backend/

# Frontend tests, lint & build
cd frontend && npx vitest run
cd frontend && npm run lint
cd frontend && npm run build
```

---

## License

MIT

<div align="center">

# Nirvana

### Your AI-powered financial research assistant — local, private, programmable.

Local AI that understands your portfolio, fetches live market data, and can take actions you approve—no cloud dependency.

[Get Started](#quick-start) · [Features](#features) · [Architecture](#architecture)

</div>

---

## Why Nirvana?

Nirvana is a local-first AI research assistant for people who want control over their stack:

- **Local & private** — Runs on your machine; data, cache, and workspace live under `~/.nirvana`. Outbound calls only when a tool needs market data or an LLM.
- **Transparent tools** — Canvas shows each step (quotes, fundamentals, ETF snapshots, portfolio summaries). Writes/deletes always ask before executing.
- **Programmable workspace** — Agents, skills, and instructions are markdown in `~/.nirvana/`. Edit a file and the next message reflects it—no redeploys.
- **Multi-model choice** — Pick Claude, GPT-4o, Gemini, or Llama per thread; defaults tuned for research vs. extraction.
- **Resilient** — SQLite for state, DuckDB for cached market data, background scheduler with sane TTLs; keeps working offline on cached data.
- **Desktop-first** — Tauri shell with fast startup and low overhead; backend stays local without cloud services.

---

## Features

### AI Agent with Real Tools

The agent isn't just a chatbot — it has **20+ tools** that interact with live market data and your personal workspace:

| Category | Tools |
|----------|-------|
| **Market Data** | Real-time quotes, fundamentals, earnings, analyst coverage, insider trades, valuations, web search |
| **Watchlists** | Create, add/remove symbols, scan for setups |
| **Portfolio** | Position summaries, sector exposure, gain/loss analysis |
| **ETFs** | Snapshot comparisons, holdings drilldown, add/remove tracking |
| **System** | Export reports, create monitors, propose actions with confirmation |

### Multi-Model Support

Switch between frontier models on the fly — use the best model for the task:

- **Claude Sonnet 4.6 / Opus 4.6 / Haiku 4.5** (Anthropic)
- **GPT-4o / GPT-4o Mini** (OpenAI)
- **Gemini 2.0 Flash / 1.5 Pro** (Google)
- **Llama 3.3 70B** (Groq)

### Programmable Workspace

Nirvana reads from `~/.nirvana/` — a file-based workspace you fully control:

```
~/.nirvana/
├── agents/          # Custom agent personas (markdown + YAML frontmatter)
├── skills/          # Reusable skill definitions injected into prompts
├── instructions/    # Custom instructions applied per-conversation
└── nirvana.db       # Local SQLite database
```

Edit these files in-app or with any text editor. Changes apply on the next message — no restart needed.

### Canvas UI

A modern streaming interface that shows the AI's work in real-time:

- **Tool activity feed** — see what the agent is doing as it works
- **Structured blocks** — charts, tables, and analysis rendered inline
- **Pending actions bar** — confirm or reject write operations before they execute
- **Command palette** (⌘K) — quick actions, conversation switching, navigation

### Desktop-Native

Built with **Tauri v2** — a lightweight native wrapper (not Electron). Fast startup, low memory, native feel on macOS.

### More

- **Portfolio import** — drag-and-drop CSV from any broker
- **ETF dashboard** — track and compare ETF holdings & performance
- **Candlestick charts** — interactive OHLCV with technical overlays
- **Earnings calendar** — upcoming reports for your watchlist
- **Memory system** — AI remembers facts across conversations
- **Session compaction** — long conversations stay fast via automatic summarization
- **Background scheduler** — market data refreshes automatically
- **DuckDB cache** — fast analytical queries over cached market data
- **Permissions & circuit breakers** — safety rails on destructive actions

---

## Quick Start

### Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- At least one LLM API key (Anthropic recommended)

### 1. Clone & install

```bash
git clone https://github.com/your-org/nirvana.git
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

Edit `.env` and add your keys:

```env
ANTHROPIC_API_KEY=sk-ant-...
SINGLE_USER_MODE=true
# Optional: add more providers
OPENAI_API_KEY=sk-...
GOOGLE_API_KEY=AI...
FMP_API_KEY=...
```

### 3. Run

```bash
# Terminal 1: Backend (auto-creates SQLite DB)
cd backend
SINGLE_USER_MODE=true uvicorn app.main:app --reload --port 8000

# Terminal 2: Frontend
cd frontend
npm run dev
```

Open **http://localhost:5173** — that's it. No database to provision, no Docker required.

### Desktop Mode (Optional)

```bash
cd frontend
npx tauri dev    # Opens native Nirvana.app window
```

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Tauri Shell (Rust)                                 │
│  ┌───────────────────────────────────────────────┐  │
│  │  React + Vite + TailwindCSS + shadcn/ui       │  │
│  │  Zustand state │ Canvas stream │ Command bar  │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────┘
                          │ HTTP + SSE
┌─────────────────────────────────────────────────────┐
│  FastAPI Backend                                    │
│  ┌────────────┐  ┌────────────┐  ┌──────────────┐  │
│  │ Agent      │  │ Market     │  │ Workspace    │  │
│  │ Harness    │  │ Data Layer │  │ (files API)  │  │
│  │ (LiteLLM)  │  │ (FMP+cache)│  │              │  │
│  └────────────┘  └────────────┘  └──────────────┘  │
│  ┌────────────┐  ┌────────────┐  ┌──────────────┐  │
│  │ Tool       │  │ Permission │  │ Memory &     │  │
│  │ Registry   │  │ System     │  │ Compaction   │  │
│  └────────────┘  └────────────┘  └──────────────┘  │
└─────────────────────────────────────────────────────┘
                          │
          ┌───────────────┼───────────────┐
          │               │               │
    ┌───────────┐   ┌───────────┐   ┌───────────┐
    │  SQLite   │   │  DuckDB   │   │ ~/.nirvana │
    │  (state)  │   │  (cache)  │   │  (config)  │
    └───────────┘   └───────────┘   └───────────┘
```

### Tech Stack

| Layer | Technology |
|-------|-----------|
| **Desktop shell** | Tauri v2 (Rust + WebView) |
| **Frontend** | React 18, Vite, TailwindCSS, shadcn/ui, Zustand, Recharts |
| **Backend** | FastAPI, SQLAlchemy, LiteLLM, APScheduler |
| **AI** | Multi-provider via LiteLLM (Anthropic, OpenAI, Google, Groq) |
| **Market data** | Financial Modeling Prep (FMP) with DuckDB analytical cache |
| **Database** | SQLite (app state) + DuckDB (market data cache) |
| **Workspace** | Markdown + YAML frontmatter files in `~/.nirvana/` |

---

## Project Structure

```
nirvana/
├── backend/
│   ├── app/
│   │   ├── lib/agent/       # AI harness, tools, permissions, memory, compaction
│   │   ├── lib/files/       # Workspace file layer (agents, skills, instructions)
│   │   ├── lib/             # Market data, caching, scheduling, portfolio
│   │   ├── models/          # SQLAlchemy models (11 tables)
│   │   ├── routes/          # FastAPI endpoints (46 routes)
│   │   └── services/        # Business logic (chat, actions)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/      # 40+ React components
│   │   ├── stores/          # Zustand state management
│   │   ├── pages/           # Route pages (Agent, Portfolio, ETF, Settings, etc.)
│   │   └── hooks/           # Custom React hooks
│   └── src-tauri/           # Tauri desktop shell (Rust)
└── docs/                    # Architecture docs, guides, plans
```

---

## Development

```bash
# Run tests
cd backend && pytest

# Lint
ruff check backend/

# Build desktop app
cd frontend && npx tauri build
```

### API Documentation

With the backend running: **http://localhost:8000/docs** (Swagger UI)

---

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `SINGLE_USER_MODE` | Yes | Set `true` for local/desktop use (bypasses auth) |
| `ANTHROPIC_API_KEY` | Yes* | Claude models |
| `OPENAI_API_KEY` | No | GPT models |
| `GOOGLE_API_KEY` | No | Gemini models |
| `GROQ_API_KEY` | No | Llama models (fast inference) |
| `FMP_API_KEY` | No | Financial Modeling Prep (market data) |
| `SECRET_KEY` | No | Session signing (auto-generated if missing) |
| `DATABASE_URL` | No | Defaults to SQLite at `~/.nirvana/nirvana.db` |

*At least one LLM provider key is required.

---

## License

MIT

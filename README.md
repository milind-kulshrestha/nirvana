<div align="center">

# Nirvana

### An agentic harness for market research.

Tools, skills, MCP servers, and sandboxed code execution, wrapped around any frontier model — pointed at any market you can get data for. Local, private, programmable.

[The Stack](#the-stack) · [Quick Start](#quick-start) · [Architecture](#architecture)

</div>

---

## The Stack

Nirvana is three layers, told as one stack.

**Runs agents.** A purpose-built harness, not a chatbot with plugins: a tool registry with Allow/Ask/Deny permissions per tool, tiered compaction that keeps long sessions fast, a scratchpad the agent uses as working memory, and multi-provider models via LiteLLM — Claude, GPT, Gemini, Llama, switched per conversation. Agents, skills, and instructions are markdown files under `~/.nirvana/`; edit them with any text editor and the next message reflects it.

**Runs code.** Analysis is computed, not recalled. The agent writes and executes Python in a sandboxed subprocess against cached market data — screens, backtests, bespoke metrics, one-off studies. Useful runs graduate into saved scripts it can call again. This is what makes it an analyst rather than a chat window.

**Keeps state — and learns from it.** You and the agent work on the same state: watchlists, portfolio, pinned artifacts, views, research notes. Results live in a workspace instead of dying in a transcript. And because markets provide ground truth, that shared state is designed to become the agent's experience buffer — memory, evaluation of past calls against actual outcomes, an agent that gets better at research the longer you use it.

<!-- TODO: screenshot/GIF — canvas mid-research: agent running a tool, artifact rendering -->

---

## What the harness gives you

### The agent runtime

- **Real tools, 20+ of them** — live quotes, fundamentals, earnings, analyst coverage, insider trades, valuations, web search, plus full read/write access to watchlists, portfolio, and ETF tracking. The agent is a first-class user of every feature.
- **Permissions and circuit breakers** — every tool is Allow, Ask, or Deny. Writes and deletes surface a pending-action bar and wait for your confirmation. Misbehaving tools trip a breaker instead of looping.
- **Tiered compaction** — long conversations stay fast: oldest tool results clear first, aggressive summarization only when needed.
- **Memory** — facts persist across conversations; the scratchpad holds working state within one.
- **MCP** — wire in external capability over stdio: broker data, alternative datasets, anything with an MCP server.
- **Multi-model** — Anthropic, OpenAI, Google, Groq via LiteLLM. Pick per conversation; defaults tuned for research vs. extraction.

### Code execution

- **Sandboxed subprocess** — timeout, memory, and environment limits on every run.
- **DuckDB cache underneath** — the agent queries cached market data analytically instead of re-fetching.
- **Scripts** — recurring analysis is saved to `~/.nirvana/scripts/` and re-run by name.

### The workspace

Everything lives in files you control:

```
~/.nirvana/
├── agents/               # Named personas (markdown + YAML frontmatter)
├── skills/               # Reusable skills injected into prompts
├── custom-instructions/  # Per-conversation instructions
├── mcp-servers/          # MCP server configs
├── scripts/              # Saved analysis code
├── research/             # Research notes and artifacts
├── views/                # Pinned, refreshing dashboard views
├── scratchpad/           # Agent working memory per conversation
├── nirvana.db            # App state (SQLite)
└── market_data.duckdb    # Analytical cache
```

Built-in surfaces — Watchlists, Portfolio, ETF, Discover — are dashboards the agent reads from and writes to. Portfolio import takes a CSV from any broker; the ETF dashboard compares holdings and performance; candlestick charts render OHLCV with technical overlays; an earnings calendar tracks your watchlist. A background scheduler keeps market data fresh, and cached data keeps the app working offline.

### The interface

- **Canvas** — streamed agent output as typed blocks (charts, tables, analysis), not a chat transcript. A tool activity feed shows each step as it runs.
- **Command palette** (Cmd+K) — quick actions, conversation switching, navigation.
- **Desktop-native** — Tauri v2, not Electron: fast startup, low memory, native feel. Runs on your machine; state lives in `~/.nirvana`. Outbound calls happen only when a tool needs market data or an LLM.

---

## Beyond equities

Equities and ETFs are the built-in reference implementation, not the ceiling. The harness is domain-agnostic: wire the data, and the same agent, permissions, code execution, and workspace apply.

- **Backtesting and systematic research** — the agent already writes and runs Python over cached OHLCV; strategy studies are a prompt away.
- **Crypto** — point an MCP server at an exchange; order books, candles, and trades flow through the same tool pipeline.
- **Prediction markets** — any market with an API is a data source; skills teach the agent the domain.
- **Order execution** — not built, and not fenced off: a broker MCP server would put trades behind the same Ask-permission gate as every other destructive action.

None of these are shipped features. They are what a harness makes possible that a stock tracker does not.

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

Open **http://localhost:5173** — no database to provision, no Docker required.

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
│  │ (LiteLLM)  │  │ (env+cache)│  │              │  │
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
| **Frontend** | React 19, Vite, TailwindCSS, shadcn/ui, Zustand, Recharts |
| **Backend** | FastAPI, SQLAlchemy, LiteLLM, APScheduler |
| **AI** | Multi-provider via LiteLLM (Anthropic, OpenAI, Google, Groq) |
| **Market data** | FMP, yfinance, SEC EDGAR behind one envelope-wrapped orchestrator, DuckDB analytical cache |
| **Database** | SQLite (app state) + DuckDB (market data cache) |
| **Workspace** | Markdown + YAML frontmatter files in `~/.nirvana/` |

---

## Project Structure

```
nirvana/
├── backend/
│   ├── app/
│   │   ├── lib/agent/       # Harness: tools, permissions, memory, compaction, code execution
│   │   ├── lib/mcp/         # MCP stdio bridge
│   │   ├── lib/files/       # Workspace file layer (agents, skills, instructions, MCP configs)
│   │   ├── lib/             # Market data, caching, scheduling, portfolio
│   │   ├── models/          # SQLAlchemy models
│   │   ├── routes/          # FastAPI endpoints
│   │   └── services/        # Business logic (chat, actions)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/      # React components (canvas, dashboards, charts)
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

# nirvana — Overview

> **Navigation aid.** This article shows WHERE things live (routes, models, files). Read actual source files before implementing new features or making changes.

**nirvana** is a python project built with fastapi, using sqlalchemy for data persistence, organized as a monorepo.

**Workspaces:** `backend` (`backend`), `frontend` (`frontend`)

## Scale

75 API routes · 17 database models · 94 UI components · 30 library files · 5 middleware layers · 30 environment variables

## Subsystems

- **[Auth](./auth.md)** — 8 routes — touches: auth, db, cache
- **[Alerts](./alerts.md)** — 5 routes — touches: auth, db
- **[Artifacts](./artifacts.md)** — 2 routes
- **[Bindings](./bindings.md)** — 1 routes — touches: auth
- **[Briefing](./briefing.md)** — 4 routes — touches: auth, db
- **[Calendar](./calendar.md)** — 1 routes — touches: auth, db
- **[Chat](./chat.md)** — 7 routes — touches: auth, db, cache
- **[Diagnostics](./diagnostics.md)** — 1 routes
- **[Files](./files.md)** — 11 routes — touches: auth, db
- **[Inbox](./inbox.md)** — 3 routes — touches: auth, db, cache
- **[Logs](./logs.md)** — 2 routes — touches: auth, db
- **[Memory](./memory.md)** — 4 routes — touches: auth, db
- **[Portfolio](./portfolio.md)** — 4 routes — touches: auth, db, upload
- **[Radar](./radar.md)** — 1 routes — touches: auth, cache
- **[Scheduler](./scheduler.md)** — 2 routes — touches: db
- **[Securities](./securities.md)** — 4 routes
- **[Settings](./settings.md)** — 8 routes — touches: db
- **[Watchlists](./watchlists.md)** — 5 routes — touches: auth, db
- **[Infra](./infra.md)** — 2 routes

**Database:** sqlalchemy, 17 models — see [database.md](./database.md)

**UI:** 94 components (react) — see [ui.md](./ui.md)

**Libraries:** 30 files — see [libraries.md](./libraries.md)

## High-Impact Files

Changes to these files have the widest blast radius across the codebase:

- `backend/app/lib/agent/tool_protocol.py` — imported by **78** files
- `backend/app/database.py` — imported by **75** files
- `frontend/src/stores/chatStore.js` — imported by **64** files
- `backend/app/models/user.py` — imported by **57** files
- `backend/app/lib/agent/builtin_tools/__init__.py` — imported by **34** files
- `backend/app/lib/agent/harness.py` — imported by **34** files

## Required Environment Variables

- `ANTHROPIC_API_KEY` — `backend/app/config.py`
- `DEFAULT_MODEL` — `backend/app/config.py`
- `EXA_API_KEY` — `backend/app/config.py`
- `FRED_API_KEY` — `backend/app/config.py`
- `GOOGLE_API_KEY` — `backend/app/config.py`
- `GROQ_API_KEY` — `backend/app/config.py`
- `KALSHI_API_KEY_ID` — `backend/app/config.py`
- `KALSHI_PRIVATE_KEY_PEM` — `backend/app/config.py`
- `LLM_CONNECTION_TIMEOUT_SECONDS` — `backend/app/config.py`
- `LLM_OVERALL_TIMEOUT_SECONDS` — `backend/app/config.py`
- `LLM_RETRY_BACKOFF_SECONDS` — `backend/app/config.py`
- `LLM_RETRY_COUNT` — `backend/app/config.py`
- _...7 more_

---
_Back to [index.md](./index.md) · Generated 2026-12-26_
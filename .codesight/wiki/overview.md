# nirvana — Overview

> **Navigation aid.** This article shows WHERE things live (routes, models, files). Read actual source files before implementing new features or making changes.

**nirvana** is a python project built with fastapi, using sqlalchemy for data persistence, organized as a monorepo.

**Workspaces:** `backend` (`backend`), `frontend` (`frontend`)

## Scale

46 API routes · 11 database models · 40 UI components · 7 library files · 5 middleware layers · 12 environment variables

## Subsystems

- **[Auth](./auth.md)** — 6 routes — touches: auth, db, cache
- **[Chat](./chat.md)** — 7 routes — touches: auth, db, cache
- **[Etf](./etf.md)** — 5 routes — touches: auth, db, cache
- **[Market](./market.md)** — 2 routes
- **[Portfolio](./portfolio.md)** — 3 routes — touches: auth, db, upload
- **[Securities](./securities.md)** — 6 routes
- **[Settings](./settings.md)** — 4 routes — touches: db, ai
- **[Skills](./skills.md)** — 4 routes — touches: auth, db
- **[Watchlists](./watchlists.md)** — 6 routes — touches: auth, db
- **[Infra](./infra.md)** — 3 routes — touches: auth, db

**Database:** sqlalchemy, 11 models — see [database.md](./database.md)

**UI:** 40 components (react) — see [ui.md](./ui.md)

## High-Impact Files

Changes to these files have the widest blast radius across the codebase:

- `frontend/src/config.js` — imported by **16** files
- `frontend/src/stores/chatStore.js` — imported by **13** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files
- `frontend/src/stores/canvasStore.js` — imported by **4** files
- `frontend/src/stores/etfStore.js` — imported by **4** files
- `frontend/src/stores/authStore.js` — imported by **3** files

## Required Environment Variables

- `ANTHROPIC_API_KEY` — `backend/app/config.py`
- `DEFAULT_MODEL` — `backend/app/config.py`
- `GOOGLE_API_KEY` — `backend/app/config.py`
- `GROQ_API_KEY` — `backend/app/config.py`
- `OPENAI_API_KEY` — `backend/app/config.py`
- `OPENBB_API_KEY` — `backend/.env.example`
- `SINGLE_USER_MODE` — `backend/app/config.py`

---
_Back to [index.md](./index.md) · Generated 2026-04-28_
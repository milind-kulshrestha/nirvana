# nirvana — Overview

> **Navigation aid.** This article shows WHERE things live (routes, models, files). Read actual source files before implementing new features or making changes.

**nirvana** is a python project built with fastapi, using sqlalchemy for data persistence, organized as a monorepo.

**Workspaces:** `backend` (`backend`), `frontend` (`frontend`)

## Scale

61 API routes · 11 database models · 58 UI components · 10 library files · 6 middleware layers · 18 environment variables

## Subsystems

- **[Auth](./auth.md)** — 7 routes — touches: auth, db, cache
- **[Chat](./chat.md)** — 7 routes — touches: auth, db, cache
- **[Etf](./etf.md)** — 5 routes — touches: auth, db, cache
- **[Files](./files.md)** — 8 routes — touches: auth, db
- **[Logs](./logs.md)** — 2 routes — touches: auth, db
- **[Memory](./memory.md)** — 4 routes — touches: auth, db
- **[Portfolio](./portfolio.md)** — 4 routes — touches: auth, db, upload
- **[Securities](./securities.md)** — 4 routes
- **[Settings](./settings.md)** — 7 routes — touches: auth, db, ai
- **[Skills](./skills.md)** — 4 routes — touches: auth, db
- **[Watchlists](./watchlists.md)** — 6 routes — touches: auth, db
- **[Infra](./infra.md)** — 3 routes — touches: auth, db

**Database:** sqlalchemy, 11 models — see [database.md](./database.md)

**UI:** 58 components (react) — see [ui.md](./ui.md)

**Libraries:** 10 files — see [libraries.md](./libraries.md)

## High-Impact Files

Changes to these files have the widest blast radius across the codebase:

- `frontend/src/stores/chatStore.js` — imported by **31** files
- `frontend/src/config.js` — imported by **21** files
- `frontend/src/stores/pinsStore.js` — imported by **9** files
- `frontend/src/stores/filesStore.js` — imported by **6** files
- `frontend/src/stores/layoutStore.js` — imported by **5** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files

## Required Environment Variables

- `ANTHROPIC_API_KEY` — `backend/app/config.py`
- `DEFAULT_MODEL` — `backend/app/config.py`
- `EMAIL` — `scripts/now_what.py`
- `EXA_API_KEY` — `backend/app/config.py`
- `GOOGLE_API_KEY` — `backend/app/config.py`
- `GROQ_API_KEY` — `backend/app/config.py`
- `NOW_WHAT_PROJECT` — `scripts/now_what.py`
- `NOW_WHAT_RECIPIENT` — `scripts/now_what.py`
- `NOW_WHAT_SENDER` — `scripts/now_what.py`
- `OPENAI_API_KEY` — `backend/app/config.py`
- `OPENBB_API_KEY` — `backend/.env.example`
- `PATH` — `scripts/now_what.py`
- _...1 more_

---
_Back to [index.md](./index.md) · Generated 2026-06-11_
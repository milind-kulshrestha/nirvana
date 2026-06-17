# Settings

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Settings subsystem handles **7 routes** and touches: auth, db, ai.

## Routes

- `GET` `/api/settings` → in: Use [auth, db, ai]
  `backend/app/routes/settings.py`
- `PUT` `/api/settings` → in: UpdateSettingsRequest [auth, db, ai]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/models` → in: Use [auth, db, ai]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/status` → in: Use [auth, db, ai]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/permissions` → in: Use [auth, db, ai]
  `backend/app/routes/settings.py`
- `PUT` `/api/settings/permissions` → in: UpdateSettingsRequest [auth, db, ai]
  `backend/app/routes/settings.py`
- `POST` `/api/settings/reset-starters` → in: Use [auth, db, ai]
  `backend/app/routes/settings.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/settings.py`

---
_Back to [overview.md](./overview.md)_
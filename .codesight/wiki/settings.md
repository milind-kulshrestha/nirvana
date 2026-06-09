# Settings

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Settings subsystem handles **4 routes** and touches: db, ai.

## Routes

- `GET` `/api/settings` [db, ai]
  `backend/app/routes/settings.py`
- `PUT` `/api/settings` → in: UpdateSettingsRequest [db, ai]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/models` [db, ai]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/status` [db, ai]
  `backend/app/routes/settings.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/settings.py`

---
_Back to [overview.md](./overview.md)_
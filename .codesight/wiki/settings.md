# Settings

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Settings subsystem handles **8 routes** and touches: db.

## Routes

- `GET` `/api/settings` → in: Use
  `backend/app/routes/settings.py`
- `PUT` `/api/settings` → in: UpdateSettingsRequest [db]
  `backend/app/routes/settings.py`
- `GET` `/api/settings/models` → in: Use
  `backend/app/routes/settings.py`
- `GET` `/api/settings/schedule-options` → in: Use
  `backend/app/routes/settings.py`
- `GET` `/api/settings/status` → in: Use
  `backend/app/routes/settings.py`
- `GET` `/api/settings/permissions` → in: Use
  `backend/app/routes/settings.py`
- `PUT` `/api/settings/permissions` → in: UpdateSettingsRequest [db]
  `backend/app/routes/settings.py`
- `POST` `/api/settings/reset-starters` → in: Use
  `backend/app/routes/settings.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/settings.py`

---
_Back to [overview.md](./overview.md)_
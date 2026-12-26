# Calendar

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Calendar subsystem handles **1 routes** and touches: auth, db.

## Routes

- `GET` `/events` → in: datetime [auth, db]
  `backend/app/routes/calendar.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/calendar.py`

---
_Back to [overview.md](./overview.md)_
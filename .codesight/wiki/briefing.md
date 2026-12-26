# Briefing

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Briefing subsystem handles **4 routes** and touches: auth, db.

## Routes

- `GET` `/latest` → in: Sessio [auth, db]
  `backend/app/routes/briefing.py`
- `POST` `/run`
  `backend/app/routes/briefing.py`
- `GET` `/outcomes` → in: Sessio [auth, db]
  `backend/app/routes/briefing.py`
- `POST` `/outcomes/evaluate` [auth]
  `backend/app/routes/briefing.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/briefing.py`

---
_Back to [overview.md](./overview.md)_
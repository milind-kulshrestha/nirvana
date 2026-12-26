# Logs

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Logs subsystem handles **2 routes** and touches: auth, db.

## Routes

- `GET` `/insights` → in: Use [auth]
  `backend/app/routes/logs.py`
- `GET` `/{conversation_id}` params(conversation_id) → in: Use [auth, db]
  `backend/app/routes/logs.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/logs.py`

---
_Back to [overview.md](./overview.md)_
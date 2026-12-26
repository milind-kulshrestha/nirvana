# Inbox

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Inbox subsystem handles **3 routes** and touches: auth, db, cache.

## Routes

- `PATCH` `/{item_id}` params(item_id) [auth, db]
  `backend/app/routes/inbox.py`
- `POST` `/mark-all-read` → in: Sessio [auth, db]
  `backend/app/routes/inbox.py`
- `GET` `/pulse` [auth, db, cache]
  `backend/app/routes/inbox.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/inbox.py`

---
_Back to [overview.md](./overview.md)_
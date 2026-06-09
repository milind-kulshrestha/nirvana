# Chat

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Chat subsystem handles **7 routes** and touches: auth, db, cache.

## Routes

- `GET` `/conversations` [auth, db, cache]
  `backend/app/routes/chat.py`
- `POST` `/conversations` → in: Use [auth, db, cache]
  `backend/app/routes/chat.py`
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db, cache]
  `backend/app/routes/chat.py`
- `DELETE` `/conversations/{conversation_id}` params(conversation_id) [auth, db, cache]
  `backend/app/routes/chat.py`
- `POST` `/send` → in: Use [auth, db, cache]
  `backend/app/routes/chat.py`
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth, db, cache]
  `backend/app/routes/chat.py`
- `GET` `/actions/pending` [auth, db, cache]
  `backend/app/routes/chat.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/chat.py`

---
_Back to [overview.md](./overview.md)_
# Memory

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Memory subsystem handles **4 routes** and touches: auth, db.

## Routes

- `GET` `/conversations/{conv_id}` params(conv_id) [auth, db]
  `backend/app/routes/memory.py`
- `DELETE` `/conversations/{conv_id}/session-memory` params(conv_id) [auth, db]
  `backend/app/routes/memory.py`
- `DELETE` `/facts` [auth, db]
  `backend/app/routes/memory.py`
- `DELETE` `/facts/{fact_id}` params(fact_id) [auth, db]
  `backend/app/routes/memory.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/memory.py`

---
_Back to [overview.md](./overview.md)_
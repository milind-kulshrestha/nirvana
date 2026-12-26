# Radar

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Radar subsystem handles **1 routes** and touches: auth, cache.

## Routes

- `GET` `/snapshot` → in: boo [auth, cache]
  `backend/app/routes/radar.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/radar.py`

---
_Back to [overview.md](./overview.md)_
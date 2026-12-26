# Artifacts

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Artifacts subsystem handles **2 routes**.

## Routes

- `GET` `/exec/{conv}/{name}` params(conv, name)
  `backend/app/routes/artifacts.py`
- `GET` `/research/{slug}/{name}` params(slug, name)
  `backend/app/routes/artifacts.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/artifacts.py`

---
_Back to [overview.md](./overview.md)_
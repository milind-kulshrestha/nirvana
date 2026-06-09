# Infra

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Infra subsystem handles **3 routes** and touches: auth, db.

## Routes

- `GET` `/` [auth, db]
  `backend/app/main.py`
- `GET` `/health` [auth, db]
  `backend/app/main.py`
- `POST` `/` → in: CreateSkillRequest [auth, db]
  `backend/app/routes/skills.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/main.py`
- `backend/app/routes/skills.py`

---
_Back to [overview.md](./overview.md)_
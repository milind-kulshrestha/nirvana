# Skills

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Skills subsystem handles **4 routes** and touches: auth, db.

## Routes

- `GET` `/system` → in: Use [auth, db]
  `backend/app/routes/skills.py`
- `GET` `/{name}` params(name) → in: Use [auth, db]
  `backend/app/routes/skills.py`
- `PUT` `/{skill_id}` params(skill_id) [auth, db]
  `backend/app/routes/skills.py`
- `DELETE` `/{skill_id}` params(skill_id) [auth, db]
  `backend/app/routes/skills.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/skills.py`

---
_Back to [overview.md](./overview.md)_
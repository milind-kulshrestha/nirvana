# Files

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Files subsystem handles **8 routes** and touches: auth, db.

## Routes

- `GET` `/{kind}` params(kind) [auth, db]
  `backend/app/routes/files.py`
- `GET` `/{kind}/{slug}` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `GET` `/{kind}/{slug}/raw` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `PUT` `/{kind}/{slug}/raw` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `POST` `/{kind}/{slug}/raw` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `POST` `/{kind}/{slug}` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `PUT` `/{kind}/{slug}` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`
- `DELETE` `/{kind}/{slug}` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/files.py`

---
_Back to [overview.md](./overview.md)_
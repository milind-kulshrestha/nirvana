# Files

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Files subsystem handles **11 routes** and touches: auth, db.

## Routes

- `GET` `/research/by-symbol/{symbol}` params(symbol) [auth]
  `backend/app/routes/files.py`
- `POST` `/views/{slug}/run` params(slug) [auth]
  `backend/app/routes/files.py`
- `GET` `/views/{slug}/run/{run_id}` params(slug, run_id) [auth]
  `backend/app/routes/files.py`
- `GET` `/{kind}` params(kind) [auth]
  `backend/app/routes/files.py`
- `GET` `/{kind}/{slug}` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `GET` `/{kind}/{slug}/raw` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `PUT` `/{kind}/{slug}/raw` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `POST` `/{kind}/{slug}/raw` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `POST` `/{kind}/{slug}` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `PUT` `/{kind}/{slug}` params(kind, slug) [auth]
  `backend/app/routes/files.py`
- `DELETE` `/{kind}/{slug}` params(kind, slug) [auth, db]
  `backend/app/routes/files.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/files.py`

---
_Back to [overview.md](./overview.md)_
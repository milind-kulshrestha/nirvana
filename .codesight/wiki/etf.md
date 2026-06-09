# Etf

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Etf subsystem handles **5 routes** and touches: auth, db, cache.

## Routes

- `GET` `/snapshot` → in: Use [auth, db, cache]
  `backend/app/routes/etf.py`
- `GET` `/holdings/{symbol}` params(symbol) → in: Use [auth, db, cache]
  `backend/app/routes/etf.py`
- `GET` `/custom` → in: Use [auth, db, cache]
  `backend/app/routes/etf.py`
- `POST` `/custom/{symbol}` params(symbol) → in: Sessio [auth, db, cache]
  `backend/app/routes/etf.py`
- `DELETE` `/custom/{symbol}` params(symbol) [auth, db, cache]
  `backend/app/routes/etf.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/etf.py`

---
_Back to [overview.md](./overview.md)_
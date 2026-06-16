# Portfolio

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Portfolio subsystem handles **4 routes** and touches: auth, db.

## Routes

- `POST` `/import` → in: UploadFile [auth, db, upload]
  `backend/app/routes/portfolio.py`
- `GET` `/positions` → in: Sessio [auth, db, upload]
  `backend/app/routes/portfolio.py`
- `PATCH` `/accounts/{account_number}` params(account_number) [auth, db, upload]
  `backend/app/routes/portfolio.py`
- `DELETE` `/positions` → in: Sessio [auth, db, upload]
  `backend/app/routes/portfolio.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/portfolio.py`

---
_Back to [overview.md](./overview.md)_
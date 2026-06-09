# Securities

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Securities subsystem handles **6 routes**.

## Routes

- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`
- `GET` `/api/securities/{symbol}/analyst` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`
- `GET` `/api/securities/{symbol}/valuation` params(symbol) → out: SecurityResponse
  `backend/app/routes/securities.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/securities.py`

---
_Back to [overview.md](./overview.md)_
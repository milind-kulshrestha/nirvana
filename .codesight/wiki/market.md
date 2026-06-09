# Market

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Market subsystem handles **2 routes**.

## Routes

- `GET` `/movers` → in: st, out: MarketMoversResponse
  `backend/app/routes/market.py`
- `GET` `/calendar` → in: st, out: MarketMoversResponse
  `backend/app/routes/market.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/market.py`

---
_Back to [overview.md](./overview.md)_
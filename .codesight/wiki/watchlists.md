# Watchlists

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Watchlists subsystem handles **6 routes** and touches: auth, db.

## Routes

- `POST` `` → in: CreateWatchlistRequest, out: list [auth, db]
  `backend/app/routes/watchlists.py`
- `DELETE` `/{watchlist_id}` params(watchlist_id) → out: list [auth, db]
  `backend/app/routes/watchlists.py`
- `PATCH` `/{watchlist_id}` params(watchlist_id) → out: list [auth, db]
  `backend/app/routes/watchlists.py`
- `GET` `/{watchlist_id}/items` params(watchlist_id) → in: Use, out: list [auth, db]
  `backend/app/routes/watchlists.py`
- `POST` `/{watchlist_id}/items` params(watchlist_id) → in: CreateWatchlistRequest, out: list [auth, db]
  `backend/app/routes/watchlists.py`
- `DELETE` `/{watchlist_id}/items/{item_id}` params(watchlist_id, item_id) → out: list [auth, db]
  `backend/app/routes/watchlists.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/watchlists.py`

---
_Back to [overview.md](./overview.md)_
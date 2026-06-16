# Auth

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Auth subsystem handles **7 routes** and touches: auth, db, cache.

## Routes

- `POST` `/register` → in: RegisterRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `POST` `/login` → in: RegisterRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `POST` `/logout` → in: RegisterRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `GET` `/me` → in: Use, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `PUT` `/me` → in: UpdateUserRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db, cache]
  `backend/app/routes/chat.py`
- `POST` `/refresh` → in: Sessio [auth, db, cache]
  `backend/app/routes/etf.py`

## Middleware

- **auth** (auth) — `backend/app/lib/auth.py`
- **auth** (auth) — `backend/app/routes/auth.py`
- **authentication** (auth) — `docs/guides/authentication.md`
- **authStore** (auth) — `frontend/src/stores/authStore.js`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/auth.py`
- `backend/app/routes/chat.py`
- `backend/app/routes/etf.py`

---
_Back to [overview.md](./overview.md)_
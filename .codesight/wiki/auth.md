# Auth

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Auth subsystem handles **8 routes** and touches: auth, db, cache.

## Routes

- `POST` `/register` → in: RegisterRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `POST` `/login` → in: RegisterRequest, out: UserResponse [auth, db]
  `backend/app/routes/auth.py`
- `POST` `/logout` → in: RegisterRequest, out: UserResponse [auth]
  `backend/app/routes/auth.py`
- `GET` `/me` → in: Use, out: UserResponse [auth]
  `backend/app/routes/auth.py`
- `PUT` `/me` → in: UpdateUserRequest, out: UserResponse [auth]
  `backend/app/routes/auth.py`
- `POST` `/refresh` → in: BackgroundTasks [cache]
  `backend/app/routes/calendar.py`
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db]
  `backend/app/routes/chat.py`
- `POST` `/actions/{action_id}/confirm/stream` params(action_id) → in: Use [auth, cache]
  `backend/app/routes/chat.py`

## Middleware

- **authentication** (auth) — `docs/guides/authentication.md`
- **authStore** (auth) — `frontend/src/stores/authStore.js`

## High-Impact Files

- `backend/app/routes/auth.py` — imported by 28 files

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/auth.py`
- `backend/app/routes/calendar.py`
- `backend/app/routes/chat.py`

---
_Back to [overview.md](./overview.md)_
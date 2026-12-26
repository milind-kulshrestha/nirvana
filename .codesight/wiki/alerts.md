# Alerts

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Alerts subsystem handles **5 routes** and touches: auth, db.

## Routes

- `GET` `/conditions` → in: Use
  `backend/app/routes/alerts.py`
- `GET` `` → in: Use [auth]
  `backend/app/routes/alerts.py`
- `POST` `` → in: AlertCreate [auth]
  `backend/app/routes/alerts.py`
- `PATCH` `/{alert_id}` params(alert_id) [auth]
  `backend/app/routes/alerts.py`
- `DELETE` `/{alert_id}` params(alert_id) [auth, db]
  `backend/app/routes/alerts.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/alerts.py`

---
_Back to [overview.md](./overview.md)_
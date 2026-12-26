# Scheduler

> **Navigation aid.** Route list and file locations extracted via AST. Read the source files listed below before implementing or modifying this subsystem.

The Scheduler subsystem handles **2 routes** and touches: db.

## Routes

- `GET` `/jobs` → in: Use
  `backend/app/routes/scheduler.py`
- `DELETE` `/jobs/{job_id}` params(job_id) [db]
  `backend/app/routes/scheduler.py`

## Source Files

Read these before implementing or modifying this subsystem:
- `backend/app/routes/scheduler.py`

---
_Back to [overview.md](./overview.md)_
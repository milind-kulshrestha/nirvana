# Libraries

> **Navigation aid.** Library inventory extracted via AST. Read the source files listed here before modifying exported functions.

**10 library files** across 4 modules

## Backend (5 files)

- `backend/alembic/env.py` — run_migrations_offline, run_migrations_online
- `backend/alembic/versions/20251129_0537_2401665fbe40_initial_schema_with_users_watchlists_.py` — upgrade, downgrade
- `backend/alembic/versions/20260207_1331_e4889cd8305d_add_ai_agent_models.py` — upgrade, downgrade
- `backend/alembic/versions/20260511_1200_b7f3e8a1d2c4_add_conversation_composition.py` — upgrade, downgrade
- `backend/alembic/versions/20260607_1000_c4a1f2d3e5b6_add_portfolio_account_type.py` — upgrade, downgrade

## Frontend (2 files)

- `frontend/src/hooks/useAISerializable.js` — useAISerializable
- `frontend/src/lib/utils.js` — cn

## Scripts (2 files)

- `scripts/analyze_agent_logs.py` — read_log, normalize_cid, available_cids, load_conversations, percentile, load_builtin_tool_defs, …
- `scripts/now_what.py` — run, gather, render, render_and_save, send, main

## Workspace (1 files)

- `workspace/openbb_fmp_report.py` — safe_fetch, fetch_all_data, df_to_html_table, build_column_summary, generate_report, get_dashboard_notes

---
_Back to [overview.md](./overview.md)_
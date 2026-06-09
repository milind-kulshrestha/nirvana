# Libraries

- `backend/alembic/env.py` — function run_migrations_offline: () -> None, function run_migrations_online: () -> None
- `backend/alembic/versions/20251129_0537_2401665fbe40_initial_schema_with_users_watchlists_.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260207_1331_e4889cd8305d_add_ai_agent_models.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/test_ratios.py` — function test_get_financial_ratios: ()
- `frontend/src/hooks/useAISerializable.js` — function useAISerializable: (componentId, serializeFn) => void
- `frontend/src/lib/utils.js` — function cn: (...inputs) => void
- `workspace/openbb_fmp_report.py`
  - function safe_fetch: (name, func, *args, **kwargs)
  - function fetch_all_data: (ticker)
  - function df_to_html_table: (df, max_rows, max_col_width) -> str
  - function build_column_summary: (df) -> str
  - function generate_report: (ticker, results, errors) -> str
  - function get_dashboard_notes: (name, df) -> str

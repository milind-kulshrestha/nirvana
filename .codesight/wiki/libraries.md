# Libraries

> **Navigation aid.** Library inventory extracted via AST. Read the source files listed here before modifying exported functions.

**30 library files** across 4 modules

## Frontend (14 files)

- `frontend/src/stores/chatStreamHelpers.js` — matchToolCall, upsertToolCall, applySubagentStep, consumeSseStream, resourcesForEvent, updateMutationToolCall, …
- `frontend/src/lib/format.js` — fmtCurrency, fmtCompact, fmtPct, fmtDelta, fmtNumber
- `frontend/src/lib/symbolNotes.js` — isTickerSubject, noteSymbol, findSymbolNote, demo
- `frontend/src/lib/schedule.js` — humanizeSchedule, humanizeCronTrigger, nextScheduleRun
- `frontend/src/lib/alertNotifications.js` — diffFiredAlerts, runAlertPoll
- `frontend/src/lib/notificationRouter.js` — setLastNotificationRoute, getLastNotificationRoute
- `frontend/src/stores/chatStore.js` — emitStateChanged, STATE_CHANGED_EVENT
- `frontend/src/hooks/useAISerializable.js` — useAISerializable
- `frontend/src/lib/isTauri.js` — isTauri
- `frontend/src/lib/notifyFiredAlert.js` — notifyFiredAlert
- `frontend/src/lib/scroll.js` — isPinnedToBottom
- `frontend/src/lib/sendNativeNotification.js` — sendNativeNotification
- `frontend/src/lib/streamIdle.js` — idleSeconds
- `frontend/src/lib/utils.js` — cn

## Backend (13 files)

- `backend/alembic/env.py` — run_migrations_offline, run_migrations_online
- `backend/alembic/versions/20251129_0537_2401665fbe40_initial_schema_with_users_watchlists_.py` — upgrade, downgrade
- `backend/alembic/versions/20260207_1331_e4889cd8305d_add_ai_agent_models.py` — upgrade, downgrade
- `backend/alembic/versions/20260511_1200_b7f3e8a1d2c4_add_conversation_composition.py` — upgrade, downgrade
- `backend/alembic/versions/20260607_1000_c4a1f2d3e5b6_add_portfolio_account_type.py` — upgrade, downgrade
- `backend/alembic/versions/20260620_1200_d5b2c3a4e6f7_add_calendar_events.py` — upgrade, downgrade
- `backend/alembic/versions/20260628_1200_a7c3e1f4b2d8_add_alerts.py` — upgrade, downgrade
- `backend/alembic/versions/20260706_1200_b8d4f2a5c3e9_add_briefing_tables.py` — upgrade, downgrade
- `backend/alembic/versions/20260707_1200_c9e5a3b6d4f0_widen_alert_symbol.py` — upgrade, downgrade
- `backend/alembic/versions/20260816_1200_d1f6a2b3c4e5_add_state_log_trigger.py` — upgrade, downgrade
- `backend/alembic/versions/20260925_1200_e2a7b3c4d5f6_add_news_item_tier_freshness.py` — upgrade, downgrade
- `backend/alembic/versions/20260926_1200_f3b8c4d5e6a7_add_news_symbol_links.py` — upgrade, downgrade
- `backend/alembic/versions/20261220_1200_a4c9d5e6f7b8_add_inbox_items_and_alert_triggers.py` — upgrade, downgrade

## Scripts (2 files)

- `scripts/analyze_agent_logs.py` — read_log, normalize_cid, available_cids, load_conversations, percentile, load_builtin_tool_defs, …
- `scripts/now_what.py` — run, gather, render, render_and_save, send, main

## Workspace (1 files)

- `workspace/openbb_fmp_report.py` — safe_fetch, fetch_all_data, df_to_html_table, build_column_summary, generate_report, get_dashboard_notes

---
_Back to [overview.md](./overview.md)_
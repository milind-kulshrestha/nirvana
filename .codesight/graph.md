# Dependency Graph

## Most Imported Files (change these carefully)

- `backend/app/lib/agent/tool_protocol.py` — imported by **78** files
- `backend/app/database.py` — imported by **75** files
- `frontend/src/stores/chatStore.js` — imported by **64** files
- `backend/app/models/user.py` — imported by **57** files
- `backend/app/lib/agent/builtin_tools/__init__.py` — imported by **34** files
- `backend/app/lib/agent/harness.py` — imported by **34** files
- `frontend/src/config.js` — imported by **32** files
- `backend/app/lib/files/base.py` — imported by **31** files
- `backend/app/lib/agent/tool_registry.py` — imported by **28** files
- `backend/app/routes/auth.py` — imported by **28** files
- `backend/app/lib/agent/config.py` — imported by **25** files
- `backend/app/models/conversation.py` — imported by **22** files
- `backend/app/lib/config_manager.py` — imported by **21** files
- `backend/app/models/briefing.py` — imported by **21** files
- `backend/app/lib/agent/turn_logger.py` — imported by **20** files
- `backend/app/models/watchlist_item.py` — imported by **19** files
- `backend/app/config.py` — imported by **18** files
- `backend/app/models/watchlist.py` — imported by **18** files
- `backend/app/lib/market_data.py` — imported by **17** files
- `backend/app/lib/files/views.py` — imported by **16** files

## Import Map (who imports what)

- `backend/app/lib/agent/tool_protocol.py` ← `backend/app/lib/agent/builtin_tools/common.py`, `backend/app/lib/agent/builtin_tools/market.py`, `backend/app/lib/agent/builtin_tools/memory.py`, `backend/app/lib/agent/builtin_tools/portfolio.py`, `backend/app/lib/agent/builtin_tools/registry.py` +73 more
- `backend/app/database.py` ← `backend/alembic/env.py`, `backend/app/lib/alerts/dispatch.py`, `backend/app/lib/alerts/evaluation.py`, `backend/app/lib/briefing/outcomes.py`, `backend/app/lib/briefing/runner.py` +70 more
- `frontend/src/stores/chatStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/ResearchPanel.jsx`, `frontend/src/components/ResearchPanel.test.jsx`, `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/canvas/CanvasStream.jsx` +59 more
- `backend/app/models/user.py` ← `backend/app/lib/agent/harness.py`, `backend/app/lib/briefing/runner.py`, `backend/app/lib/views_runner.py`, `backend/app/models/__init__.py`, `backend/app/routes/alerts.py` +52 more
- `backend/app/lib/agent/builtin_tools/__init__.py` ← `backend/app/lib/agent/builtin_tools/registry.py`, `backend/app/lib/agent/delegate_task.py`, `backend/app/lib/agent/harness.py`, `backend/app/services/action_executor.py`, `backend/app/services/chat_service.py` +29 more
- `backend/app/lib/agent/harness.py` ← `backend/app/lib/agent/delegate_task.py`, `backend/app/lib/agent/session_memory.py`, `backend/app/lib/alerts/dispatch.py`, `backend/app/lib/briefing/runner.py`, `backend/app/lib/views_runner.py` +29 more
- `frontend/src/config.js` ← `frontend/src/App.jsx`, `frontend/src/components/Earnings.jsx`, `frontend/src/components/OnboardingWizard.jsx`, `frontend/src/components/ResearchPanel.jsx`, `frontend/src/components/StockRow.jsx` +27 more
- `backend/app/lib/files/base.py` ← `backend/app/lib/agent/builtin_tools/workspace.py`, `backend/app/lib/agent/harness.py`, `backend/app/lib/agent/prompt_composition.py`, `backend/app/lib/agent/scripts.py`, `backend/app/lib/briefing/runner.py` +26 more
- `backend/app/lib/agent/tool_registry.py` ← `backend/app/lib/agent/builtin_tools/registry.py`, `backend/app/lib/agent/delegate_task.py`, `backend/tests/test_action_resume.py`, `backend/tests/test_delegate_task.py`, `backend/tests/test_harness_activity_events.py` +23 more
- `backend/app/routes/auth.py` ← `backend/app/main.py`, `backend/app/routes/alerts.py`, `backend/app/routes/artifacts.py`, `backend/app/routes/bindings.py`, `backend/app/routes/briefing.py` +23 more

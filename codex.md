# Project Context

This is a python project using fastapi with sqlalchemy.
It is a monorepo with workspaces: backend (backend), frontend (frontend).

The API has 75 routes. See .codesight/routes.md for the full route map with methods, paths, and tags.
The database has 17 models. See .codesight/schema.md for the full schema with fields, types, and relations.
The UI has 94 components. See .codesight/components.md for the full list with props.
Middleware includes: auth, cors, custom.

High-impact files (most imported, changes here affect many other files):
- backend/app/lib/agent/tool_protocol.py (imported by 78 files)
- backend/app/database.py (imported by 75 files)
- frontend/src/stores/chatStore.js (imported by 64 files)
- backend/app/models/user.py (imported by 57 files)
- backend/app/lib/agent/builtin_tools/__init__.py (imported by 34 files)
- backend/app/lib/agent/harness.py (imported by 34 files)
- frontend/src/config.js (imported by 32 files)
- backend/app/lib/files/base.py (imported by 31 files)
- backend/app/lib/agent/tool_registry.py (imported by 28 files)
- backend/app/lib/market_data.py (imported by 17 files)
- backend/app/lib/files/views.py (imported by 16 files)

Key environment variables (see .codesight/config.md for the full list):
- OPENROUTER_API_KEY (default LLM provider via LiteLLM)
- ANTHROPIC_API_KEY / OPENAI_API_KEY / GOOGLE_API_KEY / GROQ_API_KEY (optional direct provider keys)
- DEFAULT_MODEL (backend/app/config.py)
- FRED_API_KEY (macro series; optional)
- EXA_API_KEY (web search/fetch; optional)
- SINGLE_USER_MODE (true for local desktop SQLite mode)

Read .codesight/wiki/index.md for orientation (WHERE things live). Then read actual source files before implementing. Wiki articles are navigation aids, not implementation guides.
Read .codesight/CODESIGHT.md for the complete AI context map including all routes, schema, components, libraries, config, middleware, and dependency graph.

# Project Context

This is a python project using fastapi with sqlalchemy.
It is a monorepo with workspaces: backend (backend), frontend (frontend).

The API has 46 routes. See .codesight/routes.md for the full route map with methods, paths, and tags.
The database has 11 models. See .codesight/schema.md for the full schema with fields, types, and relations.
The UI has 40 components. See .codesight/components.md for the full list with props.
Middleware includes: auth, custom.

High-impact files (most imported, changes here affect many other files):
- frontend/src/config.js (imported by 16 files)
- frontend/src/stores/chatStore.js (imported by 13 files)
- frontend/src/stores/aiContextStore.js (imported by 5 files)
- frontend/src/stores/canvasStore.js (imported by 4 files)
- frontend/src/stores/etfStore.js (imported by 4 files)
- frontend/src/stores/authStore.js (imported by 3 files)
- frontend/src/stores/layoutStore.js (imported by 3 files)
- frontend/src/components/ui/badge.jsx (imported by 2 files)

Required environment variables (no defaults):
- ANTHROPIC_API_KEY (backend/app/config.py)
- DEFAULT_MODEL (backend/app/config.py)
- GOOGLE_API_KEY (backend/app/config.py)
- GROQ_API_KEY (backend/app/config.py)
- OPENAI_API_KEY (backend/app/config.py)
- OPENBB_API_KEY (backend/.env.example)
- SINGLE_USER_MODE (backend/app/config.py)

Read .codesight/wiki/index.md for orientation (WHERE things live). Then read actual source files before implementing. Wiki articles are navigation aids, not implementation guides.
Read .codesight/CODESIGHT.md for the complete AI context map including all routes, schema, components, libraries, config, middleware, and dependency graph.

# nirvana — AI Context Map

> **Stack:** fastapi | sqlalchemy | react | python
> **Monorepo:** backend, frontend

> 61 routes | 11 models | 58 components | 10 lib files | 18 env vars | 6 middleware | 28% test coverage
> **Token savings:** this file is ~5,500 tokens. Without it, AI exploration would cost ~70,500 tokens. **Saves ~65,000 tokens per conversation.**
> **Last scanned:** 2026-06-11 02:11 — re-run after significant changes

---

# Routes

## CRUD Resources

- **`/conversations`** GET | POST | GET/:id | DELETE/:id → Conversation
- **`/custom`** GET | POST | GET/:id | DELETE/:id → Custom
- **``** GET | POST | GET/:id | PUT/:id | DELETE/:id
- **`/{kind}`** POST | GET/:id | PUT/:id | DELETE/:id → {kind}
- **`/{kind}/{slug}/raw`** GET | POST | PUT/:id → Raw
- **`/{watchlist_id}/items`** GET | POST | GET/:id | DELETE/:id → Item

## Other Routes

- `GET` `/` params() [auth, db]
- `GET` `/health` params() [auth, db]
- `POST` `/register` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/login` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/logout` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `GET` `/me` params() → in: Use, out: UserResponse [auth, db]
- `PUT` `/me` params() → in: UpdateUserRequest, out: UserResponse [auth, db]
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db, cache]
- `POST` `/send` params() → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth, db, cache]
- `GET` `/actions/pending` params() [auth, db, cache]
- `GET` `/snapshot` params() → in: Use [auth, db, cache]
- `POST` `/refresh` params() → in: Sessio [auth, db, cache]
- `GET` `/holdings/{symbol}` params(symbol) → in: Use [auth, db, cache]
- `DELETE` `/conversations/{conv_id}/session-memory` params(conv_id) [auth, db]
- `DELETE` `/facts` params() [auth, db]
- `DELETE` `/facts/{fact_id}` params(fact_id) [auth, db]
- `POST` `/import` params() → in: UploadFile [auth, db, upload]
- `GET` `/positions` params() → in: Sessio [auth, db, upload]
- `PATCH` `/accounts/{account_number}` params(account_number) [auth, db, upload]
- `DELETE` `/positions` params() → in: Sessio [auth, db, upload]
- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
- `GET` `/api/settings` params() → in: Use [auth, db, ai] ✓
- `PUT` `/api/settings` params() → in: UpdateSettingsRequest [auth, db, ai] ✓
- `GET` `/api/settings/models` params() → in: Use [auth, db, ai] ✓
- `GET` `/api/settings/status` params() → in: Use [auth, db, ai] ✓
- `GET` `/api/settings/permissions` params() → in: Use [auth, db, ai] ✓
- `PUT` `/api/settings/permissions` params() → in: UpdateSettingsRequest [auth, db, ai] ✓
- `POST` `/api/settings/reset-starters` params() → in: Use [auth, db, ai] ✓
- `GET` `/system` params() → in: Use [auth, db]
- `POST` `/` params() → in: CreateSkillRequest [auth, db]

---

# Schema

### Conversation
- id: Integer (pk)
- user_id: Integer (fk, index)
- title: String (nullable)
- created_at: DateTime (default)
- updated_at: DateTime (default)
- session_memory: JSON (nullable, default)
- agent_slug: String (nullable)
- skill_slugs: JSON (nullable, default)
- mcp_server_slugs: JSON (nullable, default)
- custom_instruction_slugs: JSON (nullable, default)
- model: String (nullable)
- _relations_: user: User, messages: Message, memory_facts: MemoryFact, pending_actions: PendingAction

### EtfCustomSymbol
- symbol: String (pk)
- added_at: DateTime (default)

### MemoryFact
- id: Integer (pk)
- user_id: Integer (fk, index)
- conversation_id: Integer (fk, nullable)
- fact_type: String
- content: Text
- confidence: Float (default)
- created_at: DateTime (default)
- expires_at: DateTime (nullable)
- _relations_: user: User, conversation: Conversation

### Message
- id: Integer (pk)
- conversation_id: Integer (fk, index)
- role: String
- content: Text
- metadata_json: JSON (nullable)
- created_at: DateTime (default)
- _relations_: conversation: Conversation

### PendingAction
- id: Integer (pk)
- user_id: Integer (fk, index)
- conversation_id: Integer (fk)
- action_type: String
- action_payload: JSON (nullable)
- status: String (default)
- created_at: DateTime (default)
- resolved_at: DateTime (nullable)
- _relations_: user: User, conversation: Conversation

### PortfolioPosition
- account_number: String (pk)
- symbol: String (pk)
- account_name: String
- account_type: String (nullable)
- description: String
- position_type: String
- quantity: Float
- avg_cost_basis: Float
- cost_basis_total: Float
- broker_price: Float
- broker_price_change: Float
- current_value: Float
- today_gain_loss_dollar: Float
- today_gain_loss_pct: Float
- total_gain_loss_dollar: Float
- total_gain_loss_pct: Float
- percent_of_account: Float
- imported_at: DateTime (default)

### Skill
- id: Integer (pk)
- user_id: Integer (fk)
- name: String (index)
- description: String (nullable)
- content: Text (nullable)
- is_active: Boolean (default)
- created_at: DateTime (default)
- updated_at: DateTime (default)
- _relations_: user: User

### StateLog
- id: Integer (pk)
- user_id: Integer (fk, index)
- conversation_id: Integer (nullable, index)
- action_type: String
- before_json: JSON (nullable)
- after_json: JSON (nullable)
- applied_at: DateTime (default)
- pending_action_id: Integer (nullable)
- source: String (default)

### User
- id: Integer (pk)
- email: String (unique, index)
- password_hash: String
- created_at: DateTime (default)
- updated_at: DateTime (default)
- ai_memory_enabled: Boolean (default)
- _relations_: watchlists: Watchlist, conversations: Conversation, memory_facts: MemoryFact, pending_actions: PendingAction, skills: Skill

### Watchlist
- id: Integer (pk)
- user_id: Integer (fk, index)
- name: String
- created_at: DateTime (default)
- updated_at: DateTime (default)
- _relations_: user: User, items: WatchlistItem

### WatchlistItem
- id: Integer (pk)
- watchlist_id: Integer (fk, index)
- symbol: String
- added_at: DateTime (default)
- _relations_: watchlist: Watchlist

---

# Components

- **ProtectedRoute** — `frontend/src/App.jsx`
- **CandlestickChart** — props: symbol, ohlcv, defaultType — `frontend/src/components/CandlestickChart.jsx`
- **CommandPalette** — `frontend/src/components/CommandPalette.jsx`
- **Earnings** — props: data — `frontend/src/components/Earnings.jsx`
- **Fundamentals** — props: data — `frontend/src/components/Fundamentals.jsx`
- **InsiderTrades** — props: data — `frontend/src/components/InsiderTrades.jsx`
- **OnboardingWizard** — props: missingKeys, onComplete — `frontend/src/components/OnboardingWizard.jsx`
- **PerformanceTiles** — props: performance, compact — `frontend/src/components/PerformanceTiles.jsx`
- **PortfolioRow** — props: position, liveQuote, isExpanded, onToggle, isTradeable — `frontend/src/components/PortfolioRow.jsx`
- **SendToAIButton** — props: componentId, label — `frontend/src/components/SendToAIButton.jsx`
- **StartupScreen** — props: onReady — `frontend/src/components/StartupScreen.jsx`
- **StockRow** — props: item, onRemove, onToggle, isExpanded — `frontend/src/components/StockRow.jsx`
- **AttachmentChip** — props: context — `frontend/src/components/canvas/AttachmentChip.jsx`
- **CanvasBlock** — props: block — `frontend/src/components/canvas/CanvasBlock.jsx`
- **CanvasStream** — `frontend/src/components/canvas/CanvasStream.jsx`
- **ThreadMemoryDrawer** — `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`
- **WelcomeState** — `frontend/src/components/canvas/WelcomeState.jsx`
- **MessageBlock** — props: block — `frontend/src/components/canvas/blocks/MessageBlock.jsx`
- **NoteBlock** — props: block — `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- **ChartArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/ChartArtifact.jsx`
- **QuoteCardArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/QuoteCardArtifact.jsx`
- **TableArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/TableArtifact.jsx`
- **ToolResultArtifact** — props: toolCall — `frontend/src/components/canvas/blocks/artifacts/ToolResultArtifact.jsx`
- **ChatMessageList** — `frontend/src/components/chat/ChatMessageList.jsx`
- **PendingActionsBar** — `frontend/src/components/chat/PendingActionsBar.jsx`
- **CompositionChips** — `frontend/src/components/composer/CompositionChips.jsx`
- **ConfigureToolsModal** — props: open, onOpenChange — `frontend/src/components/composer/ConfigureToolsModal.jsx`
- **AppShell** — `frontend/src/components/layout/AppShell.jsx`
- **ComposeBar** — `frontend/src/components/layout/ComposeBar.jsx`
- **LeftSidebar** — `frontend/src/components/layout/LeftSidebar.jsx`
- **RightRail** — `frontend/src/components/layout/RightRail.jsx`
- **TopBar** — props: mode, onModeChange — `frontend/src/components/layout/TopBar.jsx`
- **ConversationLogList** — `frontend/src/components/log-inspector/ConversationLogList.jsx`
- **LogTimeline** — `frontend/src/components/log-inspector/LogTimeline.jsx`
- **RunSteps** — `frontend/src/components/rightrail/RunSteps.jsx`
- **SkillsPalette** — `frontend/src/components/rightrail/SkillsPalette.jsx`
- **SourcesPanel** — `frontend/src/components/rightrail/SourcesPanel.jsx`
- **AboutPage** — `frontend/src/components/settings/AboutPage.jsx`
- **ApiKeysPage** — `frontend/src/components/settings/ApiKeysPage.jsx`
- **AppearancePage** — `frontend/src/components/settings/AppearancePage.jsx`
- **DefaultsPage** — `frontend/src/components/settings/DefaultsPage.jsx`
- **PermissionsPage** — `frontend/src/components/settings/PermissionsPage.jsx`
- **PrivacyPage** — `frontend/src/components/settings/PrivacyPage.jsx`
- **ContextChipPicker** — `frontend/src/components/topbar/ContextChipPicker.jsx`
- **ContextChips** — `frontend/src/components/topbar/ContextChips.jsx`
- **ConfirmDialog** — props: open, title, description, confirmLabel, destructive, onConfirm, onClose — `frontend/src/components/workspace/ConfirmDialog.jsx`
- **FileEditor** — `frontend/src/components/workspace/FileEditor.jsx`
- **SlugDialog** — props: open, title, description, initialSlug, submitLabel, onSubmit, onClose — `frontend/src/components/workspace/SlugDialog.jsx`
- **AgentHub** — `frontend/src/pages/AgentHub.jsx`
- **Discover** — `frontend/src/pages/Discover.jsx`
- **ETFDashboard** — `frontend/src/pages/ETFDashboard.jsx`
- **LoginNew** — `frontend/src/pages/LoginNew.jsx`
- **Logs** — `frontend/src/pages/Logs.jsx`
- **Portfolio** — `frontend/src/pages/Portfolio.jsx`
- **Settings** — `frontend/src/pages/Settings.jsx`
- **WatchlistDetail** — `frontend/src/pages/WatchlistDetail.jsx`
- **WatchlistsNew** — `frontend/src/pages/WatchlistsNew.jsx`
- **Workspace** — `frontend/src/pages/Workspace.jsx`

---

# Libraries

- `backend/alembic/env.py` — function run_migrations_offline: () -> None, function run_migrations_online: () -> None
- `backend/alembic/versions/20251129_0537_2401665fbe40_initial_schema_with_users_watchlists_.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260207_1331_e4889cd8305d_add_ai_agent_models.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260511_1200_b7f3e8a1d2c4_add_conversation_composition.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260607_1000_c4a1f2d3e5b6_add_portfolio_account_type.py` — function upgrade: () -> None, function downgrade: () -> None
- `frontend/src/hooks/useAISerializable.js` — function useAISerializable: (componentId, serializeFn) => void
- `frontend/src/lib/utils.js` — function cn: (...inputs) => void
- `scripts/analyze_agent_logs.py`
  - function read_log: (path) -> list[dict]
  - function normalize_cid: (raw) -> str
  - function available_cids: (logs_dir) -> list[str]
  - function load_conversations: (logs_dir, since, only_cid) -> list[dict]
  - function percentile: (values, p) -> float | None
  - function load_builtin_tool_defs: () -> list[dict] | None
  - _...6 more_
- `scripts/now_what.py`
  - function run: (cmd, cwd) -> str
  - function gather: () -> dict[str, Any]
  - function render: (ctx, Any]) -> str
  - function render_and_save: (ctx, Any], out_path) -> Path
  - function send: (html_path, recipient, subject, dry_run) -> dict[str, Any]
  - function main: (argv) -> int
- `workspace/openbb_fmp_report.py`
  - function safe_fetch: (name, func, *args, **kwargs)
  - function fetch_all_data: (ticker)
  - function df_to_html_table: (df, max_rows, max_col_width) -> str
  - function build_column_summary: (df) -> str
  - function generate_report: (ticker, results, errors) -> str
  - function get_dashboard_notes: (name, df) -> str

---

# Config

## Environment Variables

- `ANTHROPIC_API_KEY` **required** — backend/app/config.py
- `CORS_ORIGINS` (has default) — backend/.env.example
- `DATABASE_URL` (has default) — backend/.env.example
- `DEBUG` (has default) — backend/.env.example
- `DEFAULT_MODEL` **required** — backend/app/config.py
- `EMAIL` **required** — scripts/now_what.py
- `EXA_API_KEY` **required** — backend/app/config.py
- `FMP_API_KEY` (has default) — backend/.env
- `GOOGLE_API_KEY` **required** — backend/app/config.py
- `GROQ_API_KEY` **required** — backend/app/config.py
- `NOW_WHAT_PROJECT` **required** — scripts/now_what.py
- `NOW_WHAT_RECIPIENT` **required** — scripts/now_what.py
- `NOW_WHAT_SENDER` **required** — scripts/now_what.py
- `OPENAI_API_KEY` **required** — backend/app/config.py
- `OPENBB_API_KEY` **required** — backend/.env.example
- `PATH` **required** — scripts/now_what.py
- `SECRET_KEY` (has default) — backend/.env.example
- `SINGLE_USER_MODE` **required** — backend/app/config.py

## Config Files

- `backend/.env.example`
- `docker-compose.yml`
- `frontend/tailwind.config.js`
- `frontend/vite.config.js`

---

# Middleware

## auth
- auth — `backend/app/lib/auth.py`
- auth — `backend/app/routes/auth.py`
- authentication — `docs/guides/authentication.md`
- authStore — `frontend/src/stores/authStore.js`

## custom
- macro-strategist — `backend/data/starter_agents/macro-strategist.md`
- 2026-03-28-market-data-strategy — `docs/plans/2026-03-28-market-data-strategy.md`

---

# Dependency Graph

## Most Imported Files (change these carefully)

- `frontend/src/stores/chatStore.js` — imported by **31** files
- `frontend/src/config.js` — imported by **21** files
- `frontend/src/stores/pinsStore.js` — imported by **9** files
- `frontend/src/stores/filesStore.js` — imported by **6** files
- `frontend/src/stores/layoutStore.js` — imported by **5** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files
- `frontend/src/stores/canvasStore.js` — imported by **4** files
- `frontend/src/stores/etfStore.js` — imported by **4** files
- `frontend/src/stores/authStore.js` — imported by **3** files
- `frontend/src/stores/themeStore.js` — imported by **3** files
- `frontend/src/components/ui/button.jsx` — imported by **3** files
- `frontend/src/components/ErrorBoundary.jsx` — imported by **3** files
- `frontend/src/components/canvas/blocks/artifacts/ToolResultArtifact.jsx` — imported by **3** files
- `frontend/src/stores/logStore.js` — imported by **3** files
- `frontend/src/hooks/useAISerializable.js` — imported by **2** files
- `frontend/src/components/SendToAIButton.jsx` — imported by **2** files
- `frontend/src/components/StockRow.jsx` — imported by **2** files
- `frontend/src/components/CandlestickChart.jsx` — imported by **2** files
- `frontend/src/components/InsiderTrades.jsx` — imported by **2** files
- `frontend/src/components/Fundamentals.jsx` — imported by **2** files

## Import Map (who imports what)

- `frontend/src/stores/chatStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/canvas/WelcomeState.jsx` +26 more
- `frontend/src/config.js` ← `frontend/src/App.jsx`, `frontend/src/components/OnboardingWizard.jsx`, `frontend/src/components/StockRow.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/composer/CompositionChips.jsx` +16 more
- `frontend/src/stores/pinsStore.js` ← `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js` +4 more
- `frontend/src/stores/filesStore.js` ← `frontend/src/components/composer/CompositionChips.jsx`, `frontend/src/components/composer/ConfigureToolsModal.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/settings/AboutPage.jsx`, `frontend/src/hooks/useFileEditor.js` +1 more
- `frontend/src/stores/layoutStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/layout/RightRail.jsx`, `frontend/src/components/layout/TopBar.jsx`
- `frontend/src/stores/aiContextStore.js` ← `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/layout/ComposeBar.jsx`, `frontend/src/components/topbar/ContextChipPicker.jsx`, `frontend/src/components/topbar/ContextChips.jsx`, `frontend/src/hooks/useAISerializable.js`
- `frontend/src/stores/canvasStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/CanvasBlock.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- `frontend/src/stores/etfStore.js` ← `frontend/src/pages/ETFDashboard.jsx`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`
- `frontend/src/stores/authStore.js` ← `frontend/src/App.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/pages/LoginNew.jsx`
- `frontend/src/stores/themeStore.js` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/settings/AppearancePage.jsx`, `frontend/src/main.jsx`

---

# Test Coverage

> **28%** of routes and models are covered by tests
> 60 test files found

## Covered Routes

- GET:
- GET:/api/settings
- PUT:/api/settings
- GET:/api/settings/models
- GET:/api/settings/status
- GET:/api/settings/permissions
- PUT:/api/settings/permissions
- POST:/api/settings/reset-starters
- POST:

## Covered Models

- Conversation
- EtfCustomSymbol
- MemoryFact
- Message
- PendingAction
- PortfolioPosition
- Skill
- StateLog
- User
- Watchlist
- WatchlistItem

---

_Generated by [codesight](https://github.com/Houseofmvps/codesight) — see your codebase clearly_
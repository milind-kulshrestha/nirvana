# nirvana — AI Context Map

> **Stack:** fastapi | sqlalchemy | react | python
> **Monorepo:** backend, frontend

> 46 routes | 11 models | 40 components | 7 lib files | 12 env vars | 5 middleware | 26% test coverage
> **Token savings:** this file is ~4,200 tokens. Without it, AI exploration would cost ~55,000 tokens. **Saves ~50,700 tokens per conversation.**
> **Last scanned:** 2026-04-28 02:25 — re-run after significant changes

---

# Routes

## CRUD Resources

- **`/conversations`** GET | POST | GET/:id | DELETE/:id → Conversation
- **`/custom`** GET | POST | GET/:id | DELETE/:id → Custom
- **``** GET | POST | GET/:id | PUT/:id | DELETE/:id
- **`/{watchlist_id}/items`** GET | POST | GET/:id | DELETE/:id → Item

## Other Routes

- `GET` `/` params() [auth, db]
- `GET` `/health` params() [auth, db]
- `POST` `/register` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/login` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/logout` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `GET` `/me` params() → in: Use, out: UserResponse [auth, db]
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db, cache]
- `POST` `/send` params() → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth, db, cache]
- `GET` `/actions/pending` params() [auth, db, cache]
- `GET` `/snapshot` params() → in: Use [auth, db, cache]
- `POST` `/refresh` params() → in: Sessio [auth, db, cache]
- `GET` `/holdings/{symbol}` params(symbol) → in: Use [auth, db, cache]
- `GET` `/movers` params() → in: st, out: MarketMoversResponse
- `GET` `/calendar` params() → in: st, out: MarketMoversResponse
- `POST` `/import` params() → in: UploadFile [auth, db, upload]
- `GET` `/positions` params() → in: Sessio [auth, db, upload]
- `DELETE` `/positions` params() → in: Sessio [auth, db, upload]
- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/analyst` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/valuation` params(symbol) → out: SecurityResponse
- `GET` `/api/settings` params() [db, ai] ✓
- `PUT` `/api/settings` params() → in: UpdateSettingsRequest [db, ai] ✓
- `GET` `/api/settings/models` params() [db, ai] ✓
- `GET` `/api/settings/status` params() [db, ai]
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
- **AnalystCoverage** — props: data, currentPrice — `frontend/src/components/AnalystCoverage.jsx`
- **CalendarWidget** — props: watchlistSymbols, filterMode — `frontend/src/components/CalendarWidget.jsx`
- **CandlestickChart** — props: symbol, ohlcv — `frontend/src/components/CandlestickChart.jsx`
- **CommandPalette** — `frontend/src/components/CommandPalette.jsx`
- **Earnings** — props: data — `frontend/src/components/Earnings.jsx`
- **EstimatesBadge** — props: estimates, currentPrice — `frontend/src/components/EstimatesBadge.jsx`
- **Fundamentals** — props: data — `frontend/src/components/Fundamentals.jsx`
- **InsiderTrades** — props: data — `frontend/src/components/InsiderTrades.jsx`
- **OnboardingWizard** — props: missingKeys, onComplete — `frontend/src/components/OnboardingWizard.jsx`
- **PerformanceTiles** — props: performance, compact — `frontend/src/components/PerformanceTiles.jsx`
- **PortfolioRow** — props: position, liveQuote, isExpanded, onToggle, isTradeable — `frontend/src/components/PortfolioRow.jsx`
- **SendToAIButton** — props: componentId, label — `frontend/src/components/SendToAIButton.jsx`
- **StartupScreen** — props: onReady — `frontend/src/components/StartupScreen.jsx`
- **StockRow** — props: item, onRemove, onToggle, isExpanded — `frontend/src/components/StockRow.jsx`
- **ValuationChart** — props: data — `frontend/src/components/ValuationChart.jsx`
- **CanvasBlock** — props: block — `frontend/src/components/canvas/CanvasBlock.jsx`
- **CanvasStream** — `frontend/src/components/canvas/CanvasStream.jsx`
- **WelcomeState** — `frontend/src/components/canvas/WelcomeState.jsx`
- **MessageBlock** — props: block — `frontend/src/components/canvas/blocks/MessageBlock.jsx`
- **NoteBlock** — props: block — `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- **ChatMessageList** — `frontend/src/components/chat/ChatMessageList.jsx`
- **AppShell** — `frontend/src/components/layout/AppShell.jsx`
- **ComposeBar** — `frontend/src/components/layout/ComposeBar.jsx`
- **LeftSidebar** — `frontend/src/components/layout/LeftSidebar.jsx`
- **RightRail** — `frontend/src/components/layout/RightRail.jsx`
- **TopBar** — props: mode, onModeChange — `frontend/src/components/layout/TopBar.jsx`
- **RunSteps** — `frontend/src/components/rightrail/RunSteps.jsx`
- **SkillsPalette** — `frontend/src/components/rightrail/SkillsPalette.jsx`
- **SourcesPanel** — `frontend/src/components/rightrail/SourcesPanel.jsx`
- **ContextChipPicker** — `frontend/src/components/topbar/ContextChipPicker.jsx`
- **ContextChips** — `frontend/src/components/topbar/ContextChips.jsx`
- **AgentHub** — `frontend/src/pages/AgentHub.jsx`
- **Discover** — `frontend/src/pages/Discover.jsx`
- **ETFDashboard** — `frontend/src/pages/ETFDashboard.jsx`
- **LoginNew** — `frontend/src/pages/LoginNew.jsx`
- **Portfolio** — `frontend/src/pages/Portfolio.jsx`
- **Settings** — `frontend/src/pages/Settings.jsx`
- **WatchlistDetail** — `frontend/src/pages/WatchlistDetail.jsx`
- **WatchlistsNew** — `frontend/src/pages/WatchlistsNew.jsx`

---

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

---

# Config

## Environment Variables

- `ANTHROPIC_API_KEY` **required** — backend/app/config.py
- `CORS_ORIGINS` (has default) — backend/.env.example
- `DATABASE_URL` (has default) — backend/.env.example
- `DEBUG` (has default) — backend/.env.example
- `DEFAULT_MODEL` **required** — backend/app/config.py
- `FMP_API_KEY` (has default) — backend/.env
- `GOOGLE_API_KEY` **required** — backend/app/config.py
- `GROQ_API_KEY` **required** — backend/app/config.py
- `OPENAI_API_KEY` **required** — backend/app/config.py
- `OPENBB_API_KEY` **required** — backend/.env.example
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
- 2026-03-28-market-data-strategy — `docs/plans/2026-03-28-market-data-strategy.md`

---

# Dependency Graph

## Most Imported Files (change these carefully)

- `frontend/src/config.js` — imported by **16** files
- `frontend/src/stores/chatStore.js` — imported by **13** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files
- `frontend/src/stores/canvasStore.js` — imported by **4** files
- `frontend/src/stores/etfStore.js` — imported by **4** files
- `frontend/src/stores/authStore.js` — imported by **3** files
- `frontend/src/stores/layoutStore.js` — imported by **3** files
- `frontend/src/components/ui/badge.jsx` — imported by **2** files
- `frontend/src/hooks/useAISerializable.js` — imported by **2** files
- `frontend/src/components/SendToAIButton.jsx` — imported by **2** files
- `frontend/src/components/StockRow.jsx` — imported by **2** files
- `frontend/src/components/ui/button.jsx` — imported by **2** files
- `frontend/src/components/ErrorBoundary.jsx` — imported by **2** files
- `frontend/src/pages/LoginNew.jsx` — imported by **1** files
- `frontend/src/pages/AgentHub.jsx` — imported by **1** files
- `frontend/src/pages/WatchlistsNew.jsx` — imported by **1** files
- `frontend/src/pages/WatchlistDetail.jsx` — imported by **1** files
- `frontend/src/pages/Settings.jsx` — imported by **1** files
- `frontend/src/pages/Discover.jsx` — imported by **1** files
- `frontend/src/pages/ETFDashboard.jsx` — imported by **1** files

## Import Map (who imports what)

- `frontend/src/config.js` ← `frontend/src/App.jsx`, `frontend/src/components/CalendarWidget.jsx`, `frontend/src/components/OnboardingWizard.jsx`, `frontend/src/components/StockRow.jsx`, `frontend/src/components/layout/TopBar.jsx` +11 more
- `frontend/src/stores/chatStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/WelcomeState.jsx`, `frontend/src/components/canvas/blocks/MessageBlock.jsx` +8 more
- `frontend/src/stores/aiContextStore.js` ← `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/layout/ComposeBar.jsx`, `frontend/src/components/topbar/ContextChipPicker.jsx`, `frontend/src/components/topbar/ContextChips.jsx`, `frontend/src/hooks/useAISerializable.js`
- `frontend/src/stores/canvasStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/CanvasBlock.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- `frontend/src/stores/etfStore.js` ← `frontend/src/pages/ETFDashboard.jsx`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`
- `frontend/src/stores/authStore.js` ← `frontend/src/App.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/pages/LoginNew.jsx`
- `frontend/src/stores/layoutStore.js` ← `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/layout/RightRail.jsx`, `frontend/src/components/layout/TopBar.jsx`
- `frontend/src/components/ui/badge.jsx` ← `frontend/src/components/AnalystCoverage.jsx`, `frontend/src/components/InsiderTrades.jsx`
- `frontend/src/hooks/useAISerializable.js` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/StockRow.jsx`
- `frontend/src/components/SendToAIButton.jsx` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/StockRow.jsx`

---

# Test Coverage

> **26%** of routes and models are covered by tests
> 42 test files found

## Covered Routes

- GET:/api/settings
- PUT:/api/settings
- GET:/api/settings/models
- GET:
- POST:

## Covered Models

- Conversation
- EtfCustomSymbol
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
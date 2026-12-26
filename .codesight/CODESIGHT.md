# nirvana — AI Context Map

> **Stack:** fastapi | sqlalchemy | react | python
> **Monorepo:** backend, frontend

> 75 routes | 17 models | 94 components | 30 lib files | 30 env vars | 5 middleware | 36% test coverage
> **Token savings:** this file is ~9,500 tokens. Without it, AI exploration would cost ~98,300 tokens. **Saves ~88,800 tokens per conversation.**
> **Last scanned:** 2026-12-26 00:46 — re-run after significant changes

---

# Routes

## CRUD Resources

- **``** GET | POST | GET/:id | PATCH/:id | DELETE/:id
- **`/conversations`** GET | POST | GET/:id | DELETE/:id → Conversation
- **`/{kind}`** POST | GET/:id | PUT/:id | DELETE/:id → {kind}
- **`/{kind}/{slug}/raw`** GET | POST | PUT/:id → Raw
- **`/{watchlist_id}/items`** GET | POST | GET/:id | DELETE/:id → Item

## Other Routes

- `GET` `/` params() ✓
- `GET` `/health` params()
- `GET` `/conditions` params() → in: Use ✓
- `GET` `/exec/{conv}/{name}` params(conv, name)
- `GET` `/research/{slug}/{name}` params(slug, name)
- `POST` `/register` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/login` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/logout` params() → in: RegisterRequest, out: UserResponse [auth]
- `GET` `/me` params() → in: Use, out: UserResponse [auth]
- `PUT` `/me` params() → in: UpdateUserRequest, out: UserResponse [auth]
- `POST` `/resolve` params() → in: ResolveRequest [auth]
- `GET` `/latest` params() → in: Sessio [auth, db]
- `POST` `/run` params() ✓
- `GET` `/outcomes` params() → in: Sessio [auth, db]
- `POST` `/outcomes/evaluate` params() [auth]
- `GET` `/events` params() → in: datetime [auth, db]
- `POST` `/refresh` params() → in: BackgroundTasks [cache]
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db]
- `POST` `/send` params() → in: Use [auth, cache] ✓
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db]
- `POST` `/actions/{action_id}/confirm/stream` params(action_id) → in: Use [auth, cache]
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth]
- `GET` `/actions/pending` params() [auth] ✓
- `GET` `/api/diagnostics/versions` params() ✓
- `GET` `/research/by-symbol/{symbol}` params(symbol) [auth]
- `POST` `/views/{slug}/run` params(slug) [auth]
- `GET` `/views/{slug}/run/{run_id}` params(slug, run_id) [auth]
- `POST` `/mark-all-read` params() → in: Sessio [auth, db]
- `GET` `/pulse` params() [auth, db, cache]
- `GET` `/insights` params() → in: Use [auth]
- `DELETE` `/conversations/{conv_id}/session-memory` params(conv_id) [auth, db]
- `DELETE` `/facts` params() [auth, db]
- `DELETE` `/facts/{fact_id}` params(fact_id) [auth, db]
- `POST` `/import` params() → in: UploadFile [auth, db, upload]
- `GET` `/positions` params() → in: Sessio [auth, db]
- `PATCH` `/accounts/{account_number}` params(account_number) [auth, db]
- `DELETE` `/positions` params() → in: Sessio [auth, db]
- `GET` `/snapshot` params() → in: boo [auth, cache]
- `GET` `/jobs` params() → in: Use
- `DELETE` `/jobs/{job_id}` params(job_id) [db]
- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
- `GET` `/api/settings` params() → in: Use ✓
- `PUT` `/api/settings` params() → in: UpdateSettingsRequest [db] ✓
- `GET` `/api/settings/models` params() → in: Use ✓
- `GET` `/api/settings/schedule-options` params() → in: Use ✓
- `GET` `/api/settings/status` params() → in: Use ✓
- `GET` `/api/settings/permissions` params() → in: Use ✓
- `PUT` `/api/settings/permissions` params() → in: UpdateSettingsRequest [db] ✓
- `POST` `/api/settings/reset-starters` params() → in: Use ✓

---

# Schema

### Alert
- id: Integer (pk)
- user_id: Integer (fk, index)
- symbol: String
- condition_type: String
- params: JSON (default)
- repeat: Boolean (default)
- status: String (default)
- message: String (nullable)
- on_trigger: String (nullable, default)
- on_trigger_prompt: String (nullable)
- on_trigger_view_slug: String (nullable)
- last_triggered_at: DateTime (nullable)
- created_at: DateTime (default)

### BriefingRun
- id: Integer (pk)
- user_id: Integer (fk, index)
- run_date: Date (index)
- status: String (default)
- started_at: DateTime (default)
- completed_at: DateTime (nullable)
- conversation_id: Integer (fk, nullable)
- view_slug: String (default)
- news_count: Integer (nullable)
- signal_count: Integer (nullable)
- shortlist_count: Integer (nullable)
- error: Text (nullable)

### Signal
- id: Integer (pk)
- user_id: Integer (fk, index)
- run_id: Integer (fk, index)
- run_date: Date (index)
- subject: String (index)
- subject_type: String (default)
- signal_type: String
- evidence: Text
- source_name: String (nullable)
- source_url: String (nullable)
- published_at: DateTime (nullable)
- confidence: Float (nullable)
- score: Integer (nullable)
- why_now: Text (nullable)
- recommended_move: String (nullable)
- included_in_briefing: Boolean (default)
- outcome_note: Text (nullable)
- outcome_score: Float (nullable)
- created_at: DateTime (default)

### NewsItem
- id: Integer (pk)
- guid_hash: String (unique, index)
- feed_name: String
- feed_url: String
- title: Text
- link: String
- summary: Text (nullable)
- source_kind: String (default)
- source_tier: Integer (default)
- published_missing: Boolean (default)
- published_at: DateTime (nullable)
- fetched_at: DateTime (default)

### NewsSymbolLink
- id: Integer (pk)
- news_item_id: Integer (fk, index)
- symbol: String (index)
- match_kind: String
- matched_text: String

### CalendarEvent
- id: Integer (pk)
- event_type: String
- title: String
- event_date: Date
- event_time: String (nullable)
- ticker: String (nullable)
- importance: String (default)
- source: String
- meta_json: JSON (nullable)
- created_at: DateTime (default)
- updated_at: DateTime (default)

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

### InboxItem
- id: Integer (pk)
- user_id: Integer (fk, index)
- kind: String (index)
- symbol: String (nullable, index)
- title: String
- summary: Text (nullable)
- status: String (default, index)
- snoozed_until: DateTime (nullable, index)
- alert_id: Integer (nullable)
- conversation_id: Integer (nullable)
- view_slug: String (nullable)
- meta_json: JSON (nullable)
- created_at: DateTime (default, index)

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
- trigger: String (nullable)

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

- **AgentHub** — `frontend/src/App.jsx`
- **CandlestickChart** — props: symbol, ohlcv, defaultType — `frontend/src/components/CandlestickChart.jsx`
- **CommandPalette** — `frontend/src/components/CommandPalette.jsx`
- **ConfirmDialog** — props: open, onOpenChange, title, description, confirmLabel, onConfirm — `frontend/src/components/ConfirmDialog.jsx`
- **Earnings** — props: data, symbol — `frontend/src/components/Earnings.jsx`
- **EarningsThisWeekWidget** — props: events, tickers — `frontend/src/components/EarningsThisWeekWidget.jsx`
- **ErrorBoundary** — `frontend/src/components/ErrorBoundary.jsx`
- **Fundamentals** — props: data — `frontend/src/components/Fundamentals.jsx`
- **InsiderTrades** — props: data — `frontend/src/components/InsiderTrades.jsx`
- **OnboardingWizard** — props: missingKeys, onComplete — `frontend/src/components/OnboardingWizard.jsx`
- **PageHeader** — props: title, subtitle, actions — `frontend/src/components/PageHeader.jsx`
- **PerformanceTiles** — props: performance, compact — `frontend/src/components/PerformanceTiles.jsx`
- **PortfolioRow** — props: position, liveQuote, isExpanded, onToggle, isTradeable — `frontend/src/components/PortfolioRow.jsx`
- **ResearchPanel** — props: symbol — `frontend/src/components/ResearchPanel.jsx`
- **SendToAIButton** — props: componentId, label — `frontend/src/components/SendToAIButton.jsx`
- **StartupScreen** — props: onReady — `frontend/src/components/StartupScreen.jsx`
- **StockRow** — props: item, onRemove, onToggle, isExpanded — `frontend/src/components/StockRow.jsx`
- **BlockRenderer** — props: block, resolved — `frontend/src/components/blocks/BlockRenderer.jsx`
- **ChartBlock** — props: block, resolved — `frontend/src/components/blocks/ChartBlock.jsx`
- **ComputeBlock** — props: block — `frontend/src/components/blocks/ComputeBlock.jsx`
- **MarkdownBlock** — props: block — `frontend/src/components/blocks/MarkdownBlock.jsx`
- **MetricGridBlock** — props: block, resolved — `frontend/src/components/blocks/MetricGridBlock.jsx`
- **QuoteCardBlock** — props: block, resolved — `frontend/src/components/blocks/QuoteCardBlock.jsx`
- **RawCollapsible** — props: value, label — `frontend/src/components/blocks/RawCollapsible.jsx`
- **TableBlock** — props: block, resolved — `frontend/src/components/blocks/TableBlock.jsx`
- **AttachmentChip** — props: context — `frontend/src/components/canvas/AttachmentChip.jsx`
- **CanvasBlock** — props: block — `frontend/src/components/canvas/CanvasBlock.jsx`
- **CanvasStream** — `frontend/src/components/canvas/CanvasStream.jsx`
- **ThreadMemoryDrawer** — `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`
- **WelcomeState** — `frontend/src/components/canvas/WelcomeState.jsx`
- **WorkingIndicator** — `frontend/src/components/canvas/WorkingIndicator.jsx`
- **MessageBlock** — props: block — `frontend/src/components/canvas/blocks/MessageBlock.jsx`
- **MutationResult** — props: toolCall — `frontend/src/components/canvas/blocks/MutationResult.jsx`
- **NoteBlock** — props: block — `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- **VerifierDisclosureBlock** — props: block, disclosure, onVerify — `frontend/src/components/canvas/blocks/VerifierDisclosureBlock.jsx`
- **ProvenanceAnnotated** — `frontend/src/components/canvas/blocks/annotateUnverifiedFigures.jsx`
- **ChartArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/ChartArtifact.jsx`
- **ExecArtifact** — props: artifact — `frontend/src/components/canvas/blocks/artifacts/ExecArtifact.jsx`
- **ExecArtifacts** — props: toolCall — `frontend/src/components/canvas/blocks/artifacts/ExecArtifacts.jsx`
- **HtmlArtifact** — props: artifact — `frontend/src/components/canvas/blocks/artifacts/HtmlArtifact.jsx`
- **QuoteCardArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/QuoteCardArtifact.jsx`
- **TableArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/TableArtifact.jsx`
- **ToolResultArtifact** — props: toolCall — `frontend/src/components/canvas/blocks/artifacts/ToolResultArtifact.jsx`
- **ChatMessageList** — `frontend/src/components/chat/ChatMessageList.jsx`
- **PendingActionsBar** — `frontend/src/components/chat/PendingActionsBar.jsx`
- **CompositionChips** — props: agent, onAgentChange, model, onModelChange, skills, instructions, onToolsChange, disabled — `frontend/src/components/composer/CompositionChips.jsx`
- **ConfigureToolsModal** — props: open, onOpenChange, skills, instructions, onApply — `frontend/src/components/composer/ConfigureToolsModal.jsx`
- **AgentDrawer** — `frontend/src/components/layout/AgentDrawer.jsx`
- **ComposeBar** — props: compact — `frontend/src/components/layout/ComposeBar.jsx`
- **GlobalTopNav** — `frontend/src/components/layout/GlobalTopNav.jsx`
- **LeftSidebar** — `frontend/src/components/layout/LeftSidebar.jsx`
- **PillarSubNav** — `frontend/src/components/layout/PillarSubNav.jsx`
- **TopBar** — props: mode, onModeChange — `frontend/src/components/layout/TopBar.jsx`
- **PinMenu** — props: isPinned, onPin, onUnpin — `frontend/src/components/layout/sidebar/SidebarFilesTree.jsx`
- **ThreadRow** — props: conversation, active, onSelect, collapsed, onHover, onLeave, preview, isHovered — `frontend/src/components/layout/sidebar/SidebarThreadRow.jsx`
- **UserPopover** — props: collapsed — `frontend/src/components/layout/sidebar/SidebarUserPopover.jsx`
- **ConversationLogList** — `frontend/src/components/log-inspector/ConversationLogList.jsx`
- **LogTimeline** — `frontend/src/components/log-inspector/LogTimeline.jsx`
- **UsageInsights** — `frontend/src/components/log-inspector/UsageInsights.jsx`
- **PositionInspector** — props: position, liveQuote, isTradeable, portfolioTotal, accountLabel, activeTab, onTabChange, ohlcv, ohlcvLoading, tabData — `frontend/src/components/portfolio/PositionInspector.jsx`
- **AboutPage** — `frontend/src/components/settings/AboutPage.jsx`
- **ApiKeysPage** — `frontend/src/components/settings/ApiKeysPage.jsx`
- **AppearancePage** — `frontend/src/components/settings/AppearancePage.jsx`
- **DefaultsPage** — `frontend/src/components/settings/DefaultsPage.jsx`
- **PermissionsPage** — `frontend/src/components/settings/PermissionsPage.jsx`
- **PrivacyPage** — `frontend/src/components/settings/PrivacyPage.jsx`
- **ContextChipPicker** — `frontend/src/components/topbar/ContextChipPicker.jsx`
- **ContextChips** — `frontend/src/components/topbar/ContextChips.jsx`
- **ScheduleEditor** — props: value, options, onChange, disabled — `frontend/src/components/views/ScheduleEditor.jsx`
- **MarketPulseStrip** — props: stocks, scopeLabel, onSelectStock — `frontend/src/components/watchlists/MarketPulseStrip.jsx`
- **Sparkline** — props: points, dir, w, h, showDot — `frontend/src/components/watchlists/Sparkline.jsx`
- **StockInspector** — props: stock, watchlistName, activeTab, onTabChange, ohlcv, ohlcvLoading, tabData, tabLoading, onRemoveStock — `frontend/src/components/watchlists/StockInspector.jsx`
- **TickerTapePane** — props: watchlists, activeWlId, activeWatchlistObj, visibleStocks, selectedStock, onSelectKey, searchQuery, quickSymbol, onQuickSymbolChange, quickAdding — `frontend/src/components/watchlists/TickerTapePane.jsx`
- **WatchlistBoardsView** — props: watchlists, stocksMap, loadingMap, onInspectStock, onOpenWatchlist, onAddStock, onRenameWatchlist, onDeleteWatchlist, onCreateWatchlist — `frontend/src/components/watchlists/WatchlistBoardsView.jsx`
- **WatchlistModals** — props: watchlists, // Create
  showCreateModal, onCloseCreate, createName, onCreateNameChange, createError, onCreateSubmit, // Rename
  showRenameModal, onCloseRename, renameName — `frontend/src/components/watchlists/WatchlistModals.jsx`
- **ConfirmDialog** — props: open, title, description, confirmLabel, destructive, onConfirm, onClose — `frontend/src/components/workspace/ConfirmDialog.jsx`
- **FileEditor** — `frontend/src/components/workspace/FileEditor.jsx`
- **SlugDialog** — props: open, title, description, initialSlug, submitLabel, onSubmit, onClose — `frontend/src/components/workspace/SlugDialog.jsx`
- **AgentHub** — `frontend/src/pages/AgentHub.jsx`
- **AlertsDashboard** — `frontend/src/pages/AlertsDashboard.jsx`
- **CalendarDashboard** — `frontend/src/pages/CalendarDashboard.jsx`
- **Login** — `frontend/src/pages/Login.jsx`
- **Logs** — `frontend/src/pages/Logs.jsx`
- **MarketRadar** — `frontend/src/pages/MarketRadar.jsx`
- **Portfolio** — `frontend/src/pages/Portfolio.jsx`
- **ResearchIndex** — `frontend/src/pages/ResearchIndex.jsx`
- **ResearchViewer** — `frontend/src/pages/ResearchViewer.jsx`
- **Settings** — `frontend/src/pages/Settings.jsx`
- **ViewPage** — `frontend/src/pages/ViewPage.jsx`
- **ViewsLayout** — `frontend/src/pages/ViewsLayout.jsx`
- **Watchlists** — `frontend/src/pages/Watchlists.jsx`
- **WorkflowConfig** — `frontend/src/pages/WorkflowConfig.jsx`
- **WorkflowsDashboard** — `frontend/src/pages/WorkflowsDashboard.jsx`
- **Workspace** — `frontend/src/pages/Workspace.jsx`

---

# Libraries

- `backend/alembic/env.py` — function run_migrations_offline: () -> None, function run_migrations_online: () -> None
- `backend/alembic/versions/20251129_0537_2401665fbe40_initial_schema_with_users_watchlists_.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260207_1331_e4889cd8305d_add_ai_agent_models.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260511_1200_b7f3e8a1d2c4_add_conversation_composition.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260607_1000_c4a1f2d3e5b6_add_portfolio_account_type.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260620_1200_d5b2c3a4e6f7_add_calendar_events.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260628_1200_a7c3e1f4b2d8_add_alerts.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260706_1200_b8d4f2a5c3e9_add_briefing_tables.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260707_1200_c9e5a3b6d4f0_widen_alert_symbol.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260816_1200_d1f6a2b3c4e5_add_state_log_trigger.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260925_1200_e2a7b3c4d5f6_add_news_item_tier_freshness.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20260926_1200_f3b8c4d5e6a7_add_news_symbol_links.py` — function upgrade: () -> None, function downgrade: () -> None
- `backend/alembic/versions/20261220_1200_a4c9d5e6f7b8_add_inbox_items_and_alert_triggers.py` — function upgrade: () -> None, function downgrade: () -> None
- `frontend/src/hooks/useAISerializable.js` — function useAISerializable: (componentId, serializeFn) => void
- `frontend/src/lib/alertNotifications.js` — function diffFiredAlerts: (prev, alerts) => void, function runAlertPoll: ({...}, prevWatermarks, notify }) => void
- `frontend/src/lib/format.js`
  - function fmtCurrency: (n) => void
  - function fmtCompact: (n) => void
  - function fmtPct: (n, {...}) => void
  - function fmtDelta: (n, render) => void
  - function fmtNumber: (n) => void
- `frontend/src/lib/isTauri.js` — function isTauri: () => void
- `frontend/src/lib/notificationRouter.js` — function setLastNotificationRoute: (route) => void, function getLastNotificationRoute: () => void
- `frontend/src/lib/notifyFiredAlert.js` — function notifyFiredAlert: (alert, {...}, showToast }) => void
- `frontend/src/lib/schedule.js`
  - function humanizeSchedule: (schedule) => void
  - function humanizeCronTrigger: (cronFields) => void
  - function nextScheduleRun: (schedule, now) => void
- `frontend/src/lib/scroll.js` — function isPinnedToBottom: (el) => void
- `frontend/src/lib/sendNativeNotification.js` — function sendNativeNotification: (alert) => void
- `frontend/src/lib/streamIdle.js` — function idleSeconds: (now, lastEventAt) => void
- `frontend/src/lib/symbolNotes.js`
  - function isTickerSubject: (subject) => void
  - function noteSymbol: (view) => void
  - function findSymbolNote: (views, symbol) => void
  - function demo: () => void
- `frontend/src/lib/utils.js` — function cn: (...inputs) => void
- `frontend/src/stores/chatStore.js` — function emitStateChanged, const STATE_CHANGED_EVENT
- `frontend/src/stores/chatStreamHelpers.js`
  - function matchToolCall: (toolCalls, event) => void
  - function upsertToolCall: (toolCalls, call) => void
  - function applySubagentStep: (toolCalls, event) => void
  - function consumeSseStream: (res, onEvent) => void
  - function resourcesForEvent
  - function updateMutationToolCall
  - _...3 more_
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
- `EXA_API_KEY` **required** — backend/app/config.py
- `FMP_API_KEY` (has default) — backend/.env
- `FRED_API_KEY` **required** — backend/app/config.py
- `GOOGLE_API_KEY` **required** — backend/app/config.py
- `GROQ_API_KEY` **required** — backend/app/config.py
- `HOME` (has default) — backend/app/lib/agent/code_execution.py
- `KALSHI_API_KEY_ID` **required** — backend/app/config.py
- `KALSHI_PRIVATE_KEY_PEM` **required** — backend/app/config.py
- `LANG` (has default) — backend/app/lib/agent/code_execution.py
- `LLM_CONNECTION_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `LLM_OVERALL_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `LLM_RETRY_BACKOFF_SECONDS` **required** — backend/app/config.py
- `LLM_RETRY_COUNT` **required** — backend/app/config.py
- `LLM_RETRY_MAX_BACKOFF_SECONDS` **required** — backend/app/config.py
- `LLM_STREAM_IDLE_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `NIRVANA_LOGS_DIR` **required** — backend/app/lib/agent/turn_logger.py
- `NIRVANA_MARKET_INTERNALS` (has default) — backend/app/config.py
- `NIRVANA_RESULTS_DIR` **required** — backend/app/lib/agent/result_store.py
- `NOW_WHAT_PROJECT` (has default) — scripts/now_what.py
- `OPENAI_API_KEY` **required** — backend/app/config.py
- `OPENBB_API_KEY` **required** — backend/.env.example
- `OPENROUTER_API_KEY` **required** — backend/app/config.py
- `PATH` (has default) — backend/app/lib/agent/code_execution.py
- `SECRET_KEY` (has default) — backend/.env.example
- `SINGLE_USER_MODE` (has default) — backend/app/config.py

## Config Files

- `backend/.env.example`
- `docker-compose.yml`
- `frontend/tailwind.config.js`
- `frontend/vite.config.js`

---

# Middleware

## custom
- macro-strategist — `backend/data/starter_agents/macro-strategist.md`
- 2026-03-28-market-data-strategy — `docs/plans/2026-03-28-market-data-strategy.md`

## cors
- test_cors_patch — `backend/tests/test_cors_patch.py`

## auth
- authentication — `docs/guides/authentication.md`
- authStore — `frontend/src/stores/authStore.js`

---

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

---

# Test Coverage

> **36%** of routes and models are covered by tests
> 203 test files found

## Covered Routes

- GET:/
- GET:/conditions
- GET:
- POST:
- POST:/run
- POST:/send
- GET:/actions/pending
- GET:/api/diagnostics/versions
- GET:/api/settings
- PUT:/api/settings
- GET:/api/settings/models
- GET:/api/settings/schedule-options
- GET:/api/settings/status
- GET:/api/settings/permissions
- PUT:/api/settings/permissions
- POST:/api/settings/reset-starters

## Covered Models

- Alert
- BriefingRun
- Signal
- NewsItem
- NewsSymbolLink
- CalendarEvent
- Conversation
- InboxItem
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

# CI/CD Pipelines

## GitHub Actions (1 workflow)

| Workflow | Triggers | Jobs | Deploy | Environments |
|---|---|---|---|---|
| Release | push | 1 | — | — |

### Secrets

- `APPLE_CERTIFICATE`
- `APPLE_CERTIFICATE_PASSWORD`
- `APPLE_ID`
- `APPLE_PASSWORD`
- `APPLE_SIGNING_IDENTITY`
- `APPLE_TEAM_ID`
- `GITHUB_TOKEN`
- `TAURI_SIGNING_PRIVATE_KEY`
- `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`

---
_Source: .github/workflows/release.yml_
_Generated by codesight-cicd-plugin_

---

# Claude Skills

Project-local slash commands available to Claude Code agents:

- `/arch-review` — Review architecture of specified path(s), or staged/unstaged git changes.
- `/arewedone` — Run structural completeness review
- `/autodoc` — Auto-Documentation Protocol
- `/bugs` — Use bug-finder agent to hunt for logical errors and potential runtime issues
- `/cc` — Create intelligent conventional commits based on conversation context
- `/changelog` — Update Changelog
- `/commit` — Create intelligent git commits based on conversation context
- `/docs` — Complete documentation workflow: review, implement fixes, and commit changes
- `/factory` — Drain ONE epic's child issues to draft PRs — two human gates (brief, green tests), then a capped autonomous worktree swarm
- `/flow` — Workflow front door — drive the use→log→issue→grill→build→ship loop and track stage state
- `/flow-kgb` — Summarize the current agent conversation and save it as a note in the Obsidian vault
- `/loop` — Parallel swarm sibling of /flow — drain open issues to draft PRs with a capped swarm of background worktree agents
- `/now-what` — Rebuild working context, then render + publish a Now-What progress report
- `/optimize` — Performance Optimization Analysis
- `/orient` — Rebuild working context after /clear
- `/pass` — De-risking passes for the /flow loop — blindspot, interview, prototype, references, plan, notes, quiz, pitch
- `/perf-check` — Check performance of specified files, or of staged/unstaged git changes.
- `/preflight` — Pre-commit scan for debug artifacts and code smells
- `/prep` — Project Context Snapshot
- `/rebase` — Rebase current branch onto remote upstream branch with smart stash handling
- `/reference` — Update Reference Documentation
- `/review` — Code Review with Project Context
- `/review-session` — UI Review Session
- `/ship` — Validate branch and generate PR description
- `/start` — Session Start
- `/ui-review` — Review UI/UX of specified files, or of staged/unstaged git changes.
- `/worktree` — Create a new git worktree that tracks the remote default branch

_Source: .claude/commands_

---

_Generated by [codesight](https://github.com/Houseofmvps/codesight) — see your codebase clearly_
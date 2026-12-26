# Database

> **Navigation aid.** Schema shapes and field types extracted via AST. Read the actual schema source files before writing migrations or query logic.

**sqlalchemy** — 17 models

### Alert

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `symbol`: String
- `condition_type`: String
- `params`: JSON _(default)_
- `repeat`: Boolean _(default)_
- `status`: String _(default)_
- `message`: String _(nullable)_
- `on_trigger`: String _(nullable, default)_
- `on_trigger_prompt`: String _(nullable)_
- `on_trigger_view_slug`: String _(nullable)_
- `last_triggered_at`: DateTime _(nullable)_
- `created_at`: DateTime _(default)_

### BriefingRun

pk: `id` (Integer) · fk: user_id, conversation_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `run_date`: Date _(index)_
- `status`: String _(default)_
- `started_at`: DateTime _(default)_
- `completed_at`: DateTime _(nullable)_
- `conversation_id`: Integer _(fk, nullable)_
- `view_slug`: String _(default)_
- `news_count`: Integer _(nullable)_
- `signal_count`: Integer _(nullable)_
- `shortlist_count`: Integer _(nullable)_
- `error`: Text _(nullable)_

### Signal

pk: `id` (Integer) · fk: user_id, run_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `run_id`: Integer _(fk, index)_
- `run_date`: Date _(index)_
- `subject`: String _(index)_
- `subject_type`: String _(default)_
- `signal_type`: String
- `evidence`: Text
- `source_name`: String _(nullable)_
- `source_url`: String _(nullable)_
- `published_at`: DateTime _(nullable)_
- `confidence`: Float _(nullable)_
- `score`: Integer _(nullable)_
- `why_now`: Text _(nullable)_
- `recommended_move`: String _(nullable)_
- `included_in_briefing`: Boolean _(default)_
- `outcome_note`: Text _(nullable)_
- `outcome_score`: Float _(nullable)_
- `created_at`: DateTime _(default)_

### NewsItem

pk: `id` (Integer)

- `id`: Integer _(pk)_
- `guid_hash`: String _(unique, index)_
- `feed_name`: String
- `feed_url`: String
- `title`: Text
- `link`: String
- `summary`: Text _(nullable)_
- `source_kind`: String _(default)_
- `source_tier`: Integer _(default)_
- `published_missing`: Boolean _(default)_
- `published_at`: DateTime _(nullable)_
- `fetched_at`: DateTime _(default)_

### NewsSymbolLink

pk: `id` (Integer) · fk: news_item_id

- `id`: Integer _(pk)_
- `news_item_id`: Integer _(fk, index)_
- `symbol`: String _(index)_
- `match_kind`: String
- `matched_text`: String

### CalendarEvent

pk: `id` (Integer)

- `id`: Integer _(pk)_
- `event_type`: String
- `title`: String
- `event_date`: Date
- `event_time`: String _(nullable)_
- `ticker`: String _(nullable)_
- `importance`: String _(default)_
- `source`: String
- `meta_json`: JSON _(nullable)_
- `created_at`: DateTime _(default)_
- `updated_at`: DateTime _(default)_

### Conversation

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `title`: String _(nullable)_
- `created_at`: DateTime _(default)_
- `updated_at`: DateTime _(default)_
- `session_memory`: JSON _(nullable, default)_
- `agent_slug`: String _(nullable)_
- `skill_slugs`: JSON _(nullable, default)_
- `mcp_server_slugs`: JSON _(nullable, default)_
- `custom_instruction_slugs`: JSON _(nullable, default)_
- `model`: String _(nullable)_
- _relations_: user: User, messages: Message, memory_facts: MemoryFact, pending_actions: PendingAction

### InboxItem

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `kind`: String _(index)_
- `symbol`: String _(nullable, index)_
- `title`: String
- `summary`: Text _(nullable)_
- `status`: String _(default, index)_
- `snoozed_until`: DateTime _(nullable, index)_
- `alert_id`: Integer _(nullable)_
- `conversation_id`: Integer _(nullable)_
- `view_slug`: String _(nullable)_
- `meta_json`: JSON _(nullable)_
- `created_at`: DateTime _(default, index)_

### MemoryFact

pk: `id` (Integer) · fk: user_id, conversation_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `conversation_id`: Integer _(fk, nullable)_
- `fact_type`: String
- `content`: Text
- `confidence`: Float _(default)_
- `created_at`: DateTime _(default)_
- `expires_at`: DateTime _(nullable)_
- _relations_: user: User, conversation: Conversation

### Message

pk: `id` (Integer) · fk: conversation_id

- `id`: Integer _(pk)_
- `conversation_id`: Integer _(fk, index)_
- `role`: String
- `content`: Text
- `metadata_json`: JSON _(nullable)_
- `created_at`: DateTime _(default)_
- _relations_: conversation: Conversation

### PendingAction

pk: `id` (Integer) · fk: user_id, conversation_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `conversation_id`: Integer _(fk)_
- `action_type`: String
- `action_payload`: JSON _(nullable)_
- `status`: String _(default)_
- `created_at`: DateTime _(default)_
- `resolved_at`: DateTime _(nullable)_
- _relations_: user: User, conversation: Conversation

### PortfolioPosition

pk: `account_number` (String)

- `account_number`: String _(pk)_
- `symbol`: String _(pk)_
- `account_name`: String
- `account_type`: String _(nullable)_
- `description`: String
- `position_type`: String
- `quantity`: Float
- `avg_cost_basis`: Float
- `cost_basis_total`: Float
- `broker_price`: Float
- `broker_price_change`: Float
- `current_value`: Float
- `today_gain_loss_dollar`: Float
- `today_gain_loss_pct`: Float
- `total_gain_loss_dollar`: Float
- `total_gain_loss_pct`: Float
- `percent_of_account`: Float
- `imported_at`: DateTime _(default)_

### Skill

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk)_
- `name`: String _(index)_
- `description`: String _(nullable)_
- `content`: Text _(nullable)_
- `is_active`: Boolean _(default)_
- `created_at`: DateTime _(default)_
- `updated_at`: DateTime _(default)_
- _relations_: user: User

### StateLog

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `conversation_id`: Integer _(nullable, index)_
- `action_type`: String
- `before_json`: JSON _(nullable)_
- `after_json`: JSON _(nullable)_
- `applied_at`: DateTime _(default)_
- `pending_action_id`: Integer _(nullable)_
- `source`: String _(default)_
- `trigger`: String _(nullable)_

### User

pk: `id` (Integer)

- `id`: Integer _(pk)_
- `email`: String _(unique, index)_
- `password_hash`: String
- `created_at`: DateTime _(default)_
- `updated_at`: DateTime _(default)_
- `ai_memory_enabled`: Boolean _(default)_
- _relations_: watchlists: Watchlist, conversations: Conversation, memory_facts: MemoryFact, pending_actions: PendingAction, skills: Skill

### Watchlist

pk: `id` (Integer) · fk: user_id

- `id`: Integer _(pk)_
- `user_id`: Integer _(fk, index)_
- `name`: String
- `created_at`: DateTime _(default)_
- `updated_at`: DateTime _(default)_
- _relations_: user: User, items: WatchlistItem

### WatchlistItem

pk: `id` (Integer) · fk: watchlist_id

- `id`: Integer _(pk)_
- `watchlist_id`: Integer _(fk, index)_
- `symbol`: String
- `added_at`: DateTime _(default)_
- _relations_: watchlist: Watchlist

## Schema Source Files

Read and edit these files when adding columns, creating migrations, or changing relations:

- `backend/app/models/user.py` — imported by **57** files
- `backend/app/models/conversation.py` — imported by **22** files
- `backend/app/models/briefing.py` — imported by **21** files
- `backend/app/models/watchlist_item.py` — imported by **19** files
- `backend/app/models/watchlist.py` — imported by **18** files

---
_Back to [overview.md](./overview.md)_
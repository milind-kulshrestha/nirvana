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

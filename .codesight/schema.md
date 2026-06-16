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

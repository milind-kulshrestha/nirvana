# Database

> **Navigation aid.** Schema shapes and field types extracted via AST. Read the actual schema source files before writing migrations or query logic.

**sqlalchemy** — 11 models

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

### EtfCustomSymbol

pk: `symbol` (String)

- `symbol`: String _(pk)_
- `added_at`: DateTime _(default)_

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

Search for ORM schema declarations:
- Drizzle: `pgTable` / `mysqlTable` / `sqliteTable`
- Prisma: `prisma/schema.prisma`
- TypeORM: `@Entity()` decorator
- SQLAlchemy: class inheriting `Base`

---
_Back to [overview.md](./overview.md)_
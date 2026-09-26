# AI Agent Architecture

**Last Updated:** 2026-04-05

The AI agent system provides conversational intelligence for stock analysis, portfolio management, and investment research. It supports 8 LLM models across 4 providers via LiteLLM, with a model selector in the chat sidebar.

## Overview

The AI agent is a full-stack feature that enables users to:
- Have natural language conversations about stocks and portfolios
- Execute tool calls for real-time market data and analysis
- Use pre-built or custom skills for specialized investment workflows
- Build personalized memory for better recommendations
- Approve pending actions before execution (watchlist modifications)

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                         Frontend                             │
├─────────────────────────────────────────────────────────────┤
│  AISidebar                                                   │
│  ├─ Chat Interface (react-markdown rendered messages)       │
│  ├─ Model Selector Dropdown (fetches /api/settings/models)  │
│  ├─ Context Window Tracker (circular SVG, token counts)     │
│  ├─ Conversation History                                    │
│  ├─ Tool Call Indicators                                    │
│  └─ Pending Action Approvals                                │
│                                                              │
│  AIToggleButton (floating open/close)                       │
│                                                              │
│  SendToAIButton + useAISerializable                         │
│  └─ Component Context Capture (StockRow, PriceChart)        │
│                                                              │
│  Zustand Stores:                                            │
│  ├─ chatStore (chat state, SSE streaming, selectedModel)    │
│  └─ aiComponentStore (component registry)                   │
└─────────────────────────────────────────────────────────────┘
                            │
                            │ REST + SSE
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                      Backend API Layer                       │
├─────────────────────────────────────────────────────────────┤
│  /api/chat/*                                                 │
│  ├─ POST /conversations - Create conversation               │
│  ├─ GET /conversations - List conversations                 │
│  ├─ GET /conversations/:id/messages - Get messages          │
│  ├─ POST /stream - SSE streaming chat endpoint              │
│  ├─ POST /actions/:id/confirm - Confirm pending action      │
│  └─ POST /actions/:id/reject - Reject pending action        │
│                                                              │
│  /api/skills/*                                               │
│  ├─ GET /skills - List all skills                           │
│  ├─ GET /skills/:id - Get skill detail                      │
│  ├─ POST /skills - Create user skill                        │
│  ├─ PUT /skills/:id - Update skill                          │
│  └─ DELETE /skills/:id - Delete skill                       │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                     Service Layer                            │
├─────────────────────────────────────────────────────────────┤
│  ChatService                                                 │
│  ├─ create_conversation()                                   │
│  ├─ add_message()                                           │
│  ├─ stream_chat() - Orchestrates agent + SSE               │
│  └─ get_conversation_history()                              │
│                                                              │
│  ActionExecutor                                              │
│  ├─ confirm_action() - Execute approved action              │
│  └─ reject_action() - Mark action as rejected               │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    AI Agent Core                             │
├─────────────────────────────────────────────────────────────┤
│  InvestmentAgent (app/agent/harness.py)                     │
│  ├─ LiteLLM-backed streaming (multi-provider)               │
│  ├─ ToolRegistry-based dispatch (replaces getattr)          │
│  ├─ CircuitBreaker: 3 consecutive / 10 total failure cap   │
│  ├─ MAX_ITERATIONS = 15 hard loop cap                       │
│  ├─ WRITE tools → auto PendingAction + action_proposed     │
│  ├─ READ tools → execute immediately                        │
│  ├─ litellm.token_counter() for context budgeting           │
│  ├─ cost_usd tracking via response._hidden_params           │
│  └─ Session-scoped Scratchpad (conv_{id}.jsonl)             │
│                                                              │
│  Tool Protocol (app/agent/tool_protocol.py)                 │
│  ├─ ToolClassification: READ / WRITE / DESTRUCTIVE          │
│  ├─ Tool: name, schema, classification, handler             │
│  ├─ ToolResult: structured output/error return type         │
│  └─ ToolContext: db, user_id, conversation_id               │
│                                                              │
│  ToolRegistry (app/agent/tool_registry.py)                  │
│  ├─ register(tool) — raises on duplicates                   │
│  ├─ merge(tools) — for FMP MCP external tools               │
│  ├─ get(name) → Tool | None                                 │
│  └─ to_api_schemas() → Anthropic-format dicts               │
│                                                              │
│  Builtin Tools (app/agent/builtin_tools.py) — 21 tools     │
│  ├─ READ: get_quote, get_watchlists, get_watchlist_items,   │
│  │   get_price_history, get_financial_ratios, search_symbol,│
│  │   get_user_memory, query_market_data, skill,             │
│  │   get_etf_snapshot, get_etf_holdings,                    │
│  │   get_portfolio_positions, get_portfolio_summary         │
│  ├─ WRITE: propose_action, create_monitor, export_report,   │
│  │   heartbeat, create_watchlist, add_to_watchlist,         │
│  │   add_etf_symbol, remove_etf_symbol,                    │
│  │   remove_from_watchlist                                  │
│  └─ DESTRUCTIVE: delete_watchlist                           │
│                                                              │
│  CircuitBreaker (app/agent/circuit_breaker.py)              │
│  ├─ record_failure() / record_success()                     │
│  └─ should_stop() — consecutive OR total threshold          │
│                                                              │
│  Scratchpad (app/agent/scratchpad.py)                       │
│  ├─ Session-scoped: ~/.nirvana/scratchpad/conv_N.jsonl      │
│  ├─ Typed entries: init, tool_result, context_clear         │
│  ├─ _replay_log() — crash recovery on restart               │
│  ├─ estimate_tokens() — litellm.token_counter() + fallback  │
│  └─ Tool call counting + Jaccard similarity dedup           │
│                                                              │
│  SkillManager (app/agent/skills.py)                         │
│  ├─ get_skills_for_prompt() - metadata for system prompt   │
│  ├─ load_skill_content(name) - full SKILL.md content        │
│  ├─ Load system skills from data/system_skills/             │
│  └─ Load user skills from database                          │
│                                                              │
│  Prompts (app/agent/prompts.py)                             │
│  ├─ TOOL_PROSE - rich per-tool descriptions (21 tools)      │
│  ├─ build_system_prompt() — includes Write Tool Behavior    │
│  └─ build_iteration_prompt(query, results, usage) - loop   │
│                                                              │
│  Model Registry (app/agent/models.py)                       │
│  ├─ MODEL_REGISTRY: 8 models × {id, display_name,          │
│  │    provider, config_key}                                 │
│  ├─ DEFAULT_MODEL = "openrouter/anthropic/claude-sonnet-4.6"│
│  └─ MEMORY_EXTRACTION_MODEL = "openrouter/anthropic/claude-haiku-4.5"
│                                                              │
│  Tool Adapter (app/agent/tool_adapter.py)                   │
│  ├─ anthropic_tools_to_openai() - input_schema→parameters  │
│  └─ convert_messages_to_openai() - prepend system msg      │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    Database Models                           │
├─────────────────────────────────────────────────────────────┤
│  Conversation                                                │
│  ├─ id, user_id, title, created_at, updated_at              │
│  └─ messages (relationship)                                 │
│                                                              │
│  Message                                                     │
│  ├─ id, conversation_id, role, content, metadata            │
│  └─ tool_calls, tool_results stored in metadata JSON        │
│                                                              │
│  MemoryFact                                                  │
│  ├─ id, user_id, fact_type, content, source_conversation    │
│  └─ Stores investment preferences, risk tolerance, goals    │
│                                                              │
│  PendingAction                                               │
│  ├─ id, user_id, conversation_id, action_type, params       │
│  └─ status (pending/confirmed/rejected), created_at         │
│                                                              │
│  Skill                                                       │
│  ├─ id, user_id, name, description, content                 │
│  └─ is_system (true for built-in skills)                    │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   External Services                          │
├─────────────────────────────────────────────────────────────┤
│  LiteLLM (unified provider interface)                        │
│  ├─ Anthropic Claude (Sonnet 4.6, Opus 4.6, Haiku 4.5)     │
│  ├─ OpenAI GPT (gpt-4o, gpt-4o-mini)                       │
│  ├─ Google Gemini (2.0 Flash, 1.5 Pro)                     │
│  └─ Groq (Llama 3.3 70B)                                   │
│                                                              │
│  FMP MCP Server (optional, Node.js subprocess)              │
│  ├─ npx financial-modeling-prep-mcp-server                  │
│  ├─ SSE connection via mcp.client.sse                       │
│  └─ Tool sets: analyst, news, statements, earnings, dcf     │
│                                                              │
│  OpenBB SDK                                                  │
│  └─ Market data (quotes, history) via FMP provider          │
└─────────────────────────────────────────────────────────────┘
```

## Key Components

### 1. Frontend Components

#### AISidebar (`frontend/src/components/ai/AISidebar.jsx`)
- Fixed right panel (400px width)
- Chat message display with `react-markdown` rendering (prose styles via `@tailwindcss/typography`)
- Context window tracker: circular SVG progress + token breakdown (input/output), color-coded by fill %
- Conversation history dropdown
- Tool call indicators (loading spinners)
- Pending action approval UI
- SSE streaming support with real-time updates

#### AIToggleButton (`frontend/src/components/ai/AIToggleButton.jsx`)
- Floating button (bottom-right)
- Opens/closes AI sidebar
- Shows unread message indicator

#### SendToAIButton (`frontend/src/components/ai/SendToAIButton.jsx`)
- Inline button for AI-registered components
- Captures component context (props, state)
- Sends context to AI with user message

#### useAISerializable Hook (`frontend/src/hooks/useAISerializable.js`)
- Registers component for AI context capture
- Provides `serialize()` function for data extraction
- Returns `componentId` for tracking

### 2. Frontend State Management

#### chatStore (`frontend/src/stores/chatStore.js`)
- Manages chat state (messages, conversations, loading)
- `selectedModel` — persisted to `localStorage` under `nirvana_selected_model`; sent in every request
- `tokenUsage` — updated from `usage` field in SSE `done` events; drives context window tracker
- `setSelectedModel(model)` — updates state + localStorage
- SSE streaming with fetch + ReadableStream
- Handles tool calls and pending actions
- Exposes actions: `sendMessage()`, `loadConversations()`, `confirmAction()`, `rejectAction()`

#### aiComponentStore (`frontend/src/stores/aiComponentStore.js`)
- Registry of AI-sendable components
- Maps `componentId` to `serialize()` functions
- Used by `SendToAIButton` to capture context

### 3. Backend API Routes

#### Chat Routes (`backend/app/routes/chat.py`)
```python
POST   /api/chat/conversations           # Create new conversation
GET    /api/chat/conversations           # List user's conversations
GET    /api/chat/conversations/:id/messages  # Get conversation messages
POST   /api/chat/stream                  # SSE streaming chat endpoint
POST   /api/chat/actions/:id/confirm     # Confirm pending action
POST   /api/chat/actions/:id/reject      # Reject pending action
```

#### Skills Routes (`backend/app/routes/skills.py`)
```python
GET    /api/skills                       # List all skills (system + user)
GET    /api/skills/:id                   # Get skill detail
POST   /api/skills                       # Create user skill
PUT    /api/skills/:id                   # Update user skill
DELETE /api/skills/:id                   # Delete user skill
```

### 4. Service Layer

#### ChatService (`backend/app/services/chat_service.py`)
- Creates and manages conversations
- Persists messages to database
- Orchestrates `InvestmentAgent` for streaming chat
- Yields SSE events: `message`, `tool_call`, `tool_result`, `done`, `error`

#### ActionExecutor (`backend/app/services/action_executor.py`)
- Executes confirmed pending actions
- Supported actions: `add_to_watchlist`, `remove_from_watchlist`, `create_watchlist`, `delete_watchlist`
- Updates action status in database
- Returns execution results

### 5. AI Agent Core

#### InvestmentAgent (`backend/app/lib/agent/harness.py`)
- Uses LiteLLM for multi-provider streaming; model validated against `MODEL_IDS`
- `ToolRegistry`-based dispatch: `self.registry.get(name).handler(input, ctx)`
- **Safety mechanisms:**
  - `CircuitBreaker(max_consecutive=3, max_total=10)` — stops after repeated tool failures
  - `MAX_ITERATIONS = 15` — hard cap prevents infinite loops
- **Permission routing:**
  - READ tools execute immediately
  - WRITE/DESTRUCTIVE tools auto-create `PendingAction` + emit `action_proposed` event
  - `propose_action` is exempt (it IS the confirmation mechanism)
- **Context management:**
  - `litellm.token_counter(model, messages)` for accurate budget estimation
  - Per-call cost from `response._hidden_params["response_cost"]` (fallback `cost_per_token`)
  - `done.usage` carries CUMULATIVE `input_tokens` / `output_tokens` / `cost_usd` summed across every LLM call in the turn (not just the final call), plus a `complete` flag that is `False` when any call lacked telemetry — unknown stays unknown, never silent measured-zero (#234). Distinct from the TurnLogger `turn_end` totals (per-call JSONL telemetry / Log Inspector); the two accumulators are independent so the Log Inspector never double-counts.
  - Session-scoped `Scratchpad(conversation_id=N)` for crash recovery
- Constants: `CONTEXT_THRESHOLD=100_000`, `KEEP_TOOL_USES=5`, `MAX_ITERATIONS=15`
- SSE events: `token`, `tool_call`, `tool_result`, `action_proposed`, `tool_limit`, `context_cleared`, `done` (with cumulative `usage`: `input_tokens`/`output_tokens`/`cost_usd`/`complete`), `error`

#### Tool Protocol (`backend/app/lib/agent/tool_protocol.py`)
- `ToolClassification` enum: `READ`, `WRITE`, `DESTRUCTIVE`
- `Tool` dataclass: `name`, `description`, `input_schema`, `classification`, `handler`, `max_result_tokens`
  - Properties: `is_read_only`, `is_destructive`
  - `to_api_schema()` — produces Anthropic-format dict
- `ToolResult`: structured return with `output`/`error`, `is_error` property, `__str__` serialization
- `ToolContext`: runtime context (`db`, `user_id`, `conversation_id`, `skill_manager`)

#### ToolRegistry (`backend/app/lib/agent/tool_registry.py`)
- Session-scoped tool pool, frozen after assembly
- `register(tool)` — raises `ValueError` on duplicates
- `merge(tools)` — for FMP MCP external tools (skips duplicates)
- `get(name) → Tool | None`, `names → set[str]`, `to_api_schemas() → list[dict]`

#### Builtin Tools (`backend/app/lib/agent/builtin_tools.py`)
- 21 standalone async handler functions: `async def handle_*(input, ctx) -> ToolResult`
- `build_builtin_registry() -> ToolRegistry` — registers all tools with correct classifications
- **READ (13):** get_quote, get_watchlists, get_watchlist_items, get_price_history, get_financial_ratios, search_symbol, get_user_memory, query_market_data, skill, get_etf_snapshot, get_etf_holdings, get_portfolio_positions, get_portfolio_summary
- **WRITE (9):** propose_action, create_monitor, export_report, heartbeat, create_watchlist, add_to_watchlist, remove_from_watchlist, add_etf_symbol, remove_etf_symbol
- **DESTRUCTIVE (1):** delete_watchlist
- `query_market_data` uses read-only DuckDB connection + expanded keyword blocklist

#### CircuitBreaker (`backend/app/lib/agent/circuit_breaker.py`)
- Dataclass: `max_consecutive`, `max_total`, `consecutive_failures`, `total_failures`
- `record_failure()` / `record_success()` / `should_stop()`

#### Scratchpad (`backend/app/lib/agent/scratchpad.py`)
- **Session-scoped:** `~/.nirvana/scratchpad/conv_{conversation_id}.jsonl` (falls back to timestamp-hash without conversation_id)
- **Typed entries:** `init`, `tool_result`, `context_clear`
- **Crash recovery:** `_replay_log()` restores `_tool_call_counts`, `_tool_queries`, `_cleared_tool_indices` on restart
- `estimate_tokens(system, query, model)` — uses `litellm.token_counter()` with `chars/3.5` fallback
- `clear_oldest_tool_results(keep)` — persists `context_clear` entries to JSONL
- Tool call counting + Jaccard similarity deduplication

#### FMPMCPManager (`backend/app/lib/fmp_mcp.py`)
- Spawns `npx financial-modeling-prep-mcp-server` subprocess on app startup
- Maintains persistent SSE connection via `mcp.client.sse.sse_client` in a background asyncio task
- `get_tools()` — lists tools from MCP server, converts to Anthropic format, caches result
- `call_tool(name, args)` — executes tool via `ClientSession.call_tool()`, returns string
- `is_fmp_tool(name)` — O(1) lookup via `_fmp_tool_names` set
- Graceful degradation: returns `False`/empty on missing Node.js, missing API key, or connection timeout
- Default tool sets: `analyst, news, statements, insider-trades, earnings, dcf`

#### SkillManager (`backend/app/lib/agent/skills.py`)
- `get_skills_for_prompt()` — returns `[{name, description}]` for system prompt injection; user skills override system on name collision
- `load_skill_content(name)` — returns full SKILL.md content (user DB first, then `data/system_skills/`)
- `get_available_skills()` — full list for UI display (existing, unchanged)
- System skills in `backend/data/system_skills/`

#### Prompts (`backend/app/lib/agent/prompts.py`)
- `TOOL_PROSE` — dict of rich 3–6 sentence tool descriptions covering what/when/when-not/tips
- `build_system_prompt(memory_facts, available_skills)` — structured sections: tool descriptions, usage policy, skills (if any), heartbeat, actions, memory, guidelines
- `build_iteration_prompt(query, tool_results, usage_status)` — rebuilds user turn: query + accumulated data + usage stats + "continue" instruction

### 6. Database Models

#### Conversation (`backend/app/models/conversation.py`)
- Tracks chat sessions per user
- Links to messages via relationship
- Auto-updates `updated_at` on new messages

#### Message (`backend/app/models/message.py`)
- Stores conversation messages
- Fields: `role` (user/assistant), `content`, `metadata` (JSON)
- Tool calls and results stored in `metadata`

#### MemoryFact (`backend/app/models/memory_fact.py`)
- Long-term user preferences and context
- Fields: `fact_type` (preference/goal/context), `content`, `source_conversation_id`
- Injected into system prompt for personalization

#### PendingAction (`backend/app/models/pending_action.py`)
- Actions awaiting user approval
- Fields: `action_type`, `params` (JSON), `status`
- Prevents unauthorized watchlist modifications

#### Skill (`backend/app/models/skill.py`)
- User-defined and system skills
- Fields: `name`, `description`, `content` (markdown)
- `is_system` flag for built-in skills

## System Skills

Five pre-built investment analysis skills shipped with the platform:

### 1. research-stock (`backend/app/agent/system_skills/research-stock.md`)
Comprehensive equity research methodology:
- Financial health analysis (revenue, margins, cash flow)
- Valuation assessment (P/E, P/B, DCF)
- Competitive positioning
- Risk factors identification
- Investment thesis synthesis

### 2. portfolio-review (`backend/app/agent/system_skills/portfolio-review.md`)
Watchlist health check and analysis:
- Diversification assessment
- Sector concentration analysis
- Risk/return profile
- Position sizing review
- Rebalancing recommendations

### 3. compare-stocks (`backend/app/agent/system_skills/compare-stocks.md`)
Side-by-side stock comparison:
- Financial metrics comparison tables
- Valuation multiples analysis
- Growth trajectory comparison
- Relative strengths/weaknesses
- Investment preference recommendation

### 4. earnings-preview (`backend/app/agent/system_skills/earnings-preview.md`)
Pre-earnings analysis framework:
- Consensus estimates review
- Historical beat/miss patterns
- Key metrics to watch
- Guidance expectations
- Risk factors for earnings

### 5. watchlist-scan (`backend/app/agent/system_skills/watchlist-scan.md`)
Quick scan for opportunities and risks:
- Price action alerts (breakouts, breakdowns)
- Momentum indicators
- Support/resistance levels
- Volume anomalies
- News-driven catalysts

## Tool Execution Flow

```mermaid
sequenceDiagram
    User->>Frontend: "What's the P/E ratio for AAPL?"
    Frontend->>API: POST /api/chat/stream (SSE)
    API->>ChatService: stream_chat()
    ChatService->>InvestmentAgent: chat_stream()
    InvestmentAgent->>Claude: messages.stream()
    Claude-->>InvestmentAgent: tool_use: get_stock_quote("AAPL")
    InvestmentAgent->>ToolExecutor: execute_tool()
    ToolExecutor->>OpenBB: get_quote("AAPL")
    OpenBB-->>ToolExecutor: {price: 180.50, pe_ratio: 28.5, ...}
    ToolExecutor-->>InvestmentAgent: tool_result
    InvestmentAgent->>Claude: continue with tool_result
    Claude-->>InvestmentAgent: text: "AAPL P/E is 28.5..."
    InvestmentAgent-->>ChatService: yield events
    ChatService-->>API: SSE: message chunks
    API-->>Frontend: EventSource events
    Frontend->>User: Display "AAPL P/E is 28.5..."
```

## Pending Action Flow

For actions requiring approval (watchlist modifications):

```mermaid
sequenceDiagram
    User->>Frontend: "Add TSLA to my Tech watchlist"
    Frontend->>API: POST /api/chat/stream
    API->>InvestmentAgent: chat_stream()
    InvestmentAgent->>Claude: messages.stream()
    Claude-->>InvestmentAgent: tool_use: propose_action()
    InvestmentAgent->>ToolExecutor: execute propose_action
    ToolExecutor->>Database: Create PendingAction
    Database-->>ToolExecutor: action_id
    ToolExecutor-->>InvestmentAgent: {action_id, status: "pending"}
    InvestmentAgent-->>Frontend: SSE: pending_action event
    Frontend->>User: Show approval UI
    User->>Frontend: Click "Approve"
    Frontend->>API: POST /api/chat/actions/:id/confirm
    API->>ActionExecutor: confirm_action()
    ActionExecutor->>Database: Add WatchlistItem
    ActionExecutor->>Database: Update PendingAction.status = "confirmed"
    ActionExecutor-->>API: {success: true}
    API-->>Frontend: Action confirmed
    Frontend->>User: "TSLA added to Tech watchlist"
```

## Memory System

The agent extracts memory facts from conversations to personalize future interactions:

**Fact Types:**
- `preference` - Investment style, sector preferences, risk tolerance
- `goal` - Financial goals, time horizon, target allocations
- `context` - Account details, tax situation, constraints

**Extraction:**
- Happens automatically after each conversation turn
- Claude identifies relevant user information
- Stored in `MemoryFact` model linked to user
- Injected into system prompt on subsequent conversations

**Example:**
```
User: "I'm a conservative investor focused on dividend stocks"
→ Creates MemoryFact:
  fact_type: "preference"
  content: "Conservative investor preferring dividend-paying stocks"
  source_conversation_id: 123
```

## Configuration

### Environment Variables
```bash
# Anthropic (required for default model)
ANTHROPIC_API_KEY=sk-ant-...

# Additional providers (optional)
OPENAI_API_KEY=sk-...
GOOGLE_API_KEY=AIza...
GROQ_API_KEY=gsk_...

# Override default model (optional)
DEFAULT_MODEL=openrouter/anthropic/claude-sonnet-4.6
```

### Backend Config (`backend/app/config.py`)
```python
ANTHROPIC_API_KEY: str   # env or config.json
OPENAI_API_KEY: str      # env or config.json
GOOGLE_API_KEY: str      # env or config.json
GROQ_API_KEY: str        # env or config.json
DEFAULT_MODEL: str       # env or config.json, default "openrouter/anthropic/claude-sonnet-4.6"
```

### config.json keys (`~/.nirvana/config.json`)
```json
{
  "anthropic_api_key": "...",
  "openai_api_key": "...",
  "google_api_key": "...",
  "groq_api_key": "...",
  "default_model": "openrouter/anthropic/claude-sonnet-4.6"
}
```

## Security Considerations

1. **API Key Protection**
   - `ANTHROPIC_API_KEY` stored in environment, never in code
   - Not exposed to frontend

2. **User Isolation**
   - All queries filtered by `current_user`
   - Cannot access other users' conversations or watchlists

3. **Action Approval**
   - Watchlist modifications require explicit user confirmation
   - Prevents unintended portfolio changes

4. **Input Validation**
   - All tool parameters validated (symbol format, IDs)
   - Rate limiting on API endpoints (TODO)

## Performance Considerations

1. **SSE Streaming**
   - Reduces perceived latency
   - User sees responses as they're generated
   - Tool calls shown with loading indicators

2. **Database Indexes**
   - `pending_actions.user_id` indexed for fast lookups
   - `message.conversation_id` ordered for chronological retrieval

3. **Caching** (TODO)
   - Cache frequent stock quotes
   - Cache skill definitions

## Testing

### Unit Tests (TODO)
- Tool execution with mocked OpenBB
- Memory fact extraction
- Action executor logic

### Integration Tests (TODO)
- End-to-end chat flow
- SSE streaming
- Pending action workflow

### Manual Testing
```bash
# Start backend with AI agent
docker-compose up -d
docker-compose logs -f backend

# Frontend (separate terminal)
cd frontend && npm run dev

# Test workflow:
1. Login at http://localhost:5173
2. Click AI toggle button
3. Ask: "What's the current price of AAPL?"
4. Verify tool call indicator shows
5. Verify response with quote data
6. Ask: "Add AAPL to my watchlist"
7. Verify pending action approval UI
8. Approve action
9. Verify AAPL added to watchlist
```

## Future Enhancements

1. **Additional Tools**
   - News sentiment analysis
   - Earnings transcript analysis
   - Insider trading data
   - Analyst recommendations

2. **Enhanced Skills**
   - Chart pattern recognition
   - Options strategy analyzer
   - Portfolio optimizer
   - Risk scenario analysis

3. **Multi-modal Capabilities**
   - Image analysis (chart screenshots)
   - Document parsing (10-K, 10-Q)

4. **Collaboration**
   - Share conversations with other users
   - Collaborative watchlist analysis

5. **Automation**
   - Scheduled portfolio reviews
   - Automated alerts based on AI analysis

## Troubleshooting

### "AI agent not responding"
- Check `ANTHROPIC_API_KEY` in docker-compose.yml
- Verify backend logs: `docker-compose logs backend`
- Check API quota limits

### "Tool calls failing"
- Check OpenBB API key (`OPENBB_API_KEY`)
- Verify symbol format (uppercase, valid ticker)
- Check backend logs for error details

### "Pending actions not executing"
- Verify action status in database: `SELECT * FROM pending_actions;`
- Check user permissions (must own the watchlist)
- Review backend logs for action executor errors

### "Memory facts not persisting"
- Check database connection
- Verify `ai_memory_enabled` flag on User model
- Inspect the `memory_extraction` events in the conversation's turn log
  (`~/.nirvana/logs/{cid}.jsonl`). Each carries a typed `outcome`:
  `success | no-facts | incomplete | malformed | schema-invalid |
  provider-error`. `no-facts` is an intentional empty result (nothing worth
  remembering); the others are failures. The event records usage/cost but
  never the extracted content.

## Related Documentation

- [Backend Architecture](backend.md) - Overall backend structure
- [Database Schema](database.md) - Database models and relationships
- [Frontend Architecture](frontend.md) - React components and state
- [Authentication Guide](../../guides/authentication.md) - Session management

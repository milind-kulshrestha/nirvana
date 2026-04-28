# Agent Workspace — Investment Research Platform

**Date:** 2026-04-23
**Status:** Approved (2026-04-27)
**Branch:** `feature/agent-workspace` (to be created at Phase 1 start)
**Supersedes:** parts of `2026-03-31-ai-platform-evolution.md`

---

## Context

Nirvana's foundation is complete: portfolio, watchlists, ETF dashboard, and market data pages work. The AI chat sidebar exists and uses a typed tool registry (delivered in `2026-04-05-agent-harness-redesign.md`). The next step is turning Nirvana from "a watchlist app with an AI sidebar" into an **Investment Research Workspace** where users create named, purpose-built AI personas ("Macro Strategist", "Contrarian Bear", "Deep Research"), compose them with skills and external data sources, and chat with them in a dedicated three-pane workspace.

Two parallel concerns drive the architecture:

1. **App data layer** — every market data operation needs a resilient fallback chain (FMP → yfinance → ...) that is invisible to the user but power-user configurable. This is the LangAlpha Protocol-based data abstraction, applied to Nirvana's own data consumers (watchlists, portfolio, charts).

2. **Agent tool layer** — users define their agents' external reach by toggling MCP servers. No auto-fallback; user picks explicitly. Built-in MCPs ship out of the box (fmp, yfinance, sec-edgar, tavily-web) and share API keys with the app data layer. User-added MCP servers v1: stdio subprocess only.

The intended outcome: a user can create a "Macro Strategist" agent (Sonnet, focused system prompt, yield-curve skill, fmp+sec-edgar MCP servers), start a thread, attach a watchlist artifact, and get research bounded by that agent's persona — while past threads remain frozen against the agent config they were born with.

---

## Locked Mental Model

| Concept | Definition | Notes |
|---|---|---|
| **Agent** | Named persona: `{name, system_prompt, custom_instructions, model, mcp_servers[], skills[], icon}` | Internal tools (portfolio/watchlist/pending_action) always available; not toggleable. |
| **Thread** | One chat session bound to one agent. | Soft snapshot at creation: prompt/instructions/model/selected skill slugs + MCP server ids are frozen; skill bodies + MCP tool schemas resolve at runtime. See "Snapshot Freeze Model" below. |
| **Skill** | Claude Agent Skills spec: `SKILL.md` + YAML frontmatter + optional reference files + optional Python scripts. | Progressive disclosure: only `name` + `description` in system prompt; body loaded via `skill()` tool call. Scripts run via subprocess with resource limits. |
| **Internal tool** | Python function acting on Nirvana's own data (watchlist, portfolio, monitors). | Always available to every agent; write-classified tools route through existing `PendingAction` confirmation. |
| **MCP server** | Stdio subprocess exposing external data tools to agents. | Added globally in Settings > MCP Servers. Server-level toggle per agent. Built-ins share app API keys. |
| **Provider** | Module implementing a data Protocol (Quote, News, Fundamentals, Filings). | Used by app data layer for fallback chain. Also wrapped as MCP server for agent consumption. |
| **Fallback chain** | Ordered list of providers per operation, editable in Settings > Data Providers. | Triggers on HTTP error, timeout, exception, OR empty result. App-layer only. Agents see no auto-fallback. |
| **Workspace pane** | 3-column UI: agent list (left) · active thread (center) · skills/instructions inspector (right, read-only). | Agent editing lives in Settings > Agents, not in the pane. |

---

## Snapshot Freeze Model (Soft Freeze v1)

A thread snapshot freezes **identity and selection**, not **runtime content**:

| Snapshotted (frozen for thread lifetime) | Resolved at runtime (current state wins) |
|---|---|
| `system_prompt`, `custom_instructions` | Skill body (`SKILL.md` + scripts on disk) |
| `model` | MCP server `command`/`args`/`env` (current registry entry) |
| `mcp_server_ids[]` (which servers) | MCP tool schemas (returned by `list_tools` at thread start) |
| `skill_slugs[]` (which skills) | Internal tool implementations |
| `snapshot_version` (int; bumped if shape ever changes) | `Conversation.session_memory` (Haiku-extracted summary + key_facts; accumulates per turn, never frozen — see "Prompt Assembly" below) |

**Why soft, not strict:** Strict freezing (content hashes for skills, full tool-schema snapshots for MCP) doubles snapshot storage and creates a "thread is using stale skill" UX problem we'd then have to surface and resolve. Soft freezing matches how users intuit "I edited the skill — of course past chats use the new version too." Reproducibility of skill-script output then depends on user discipline — same contract as a Jupyter notebook.

**Inspector responsibility (Phase 5):** Two visually distinct panels — top "Snapshot (frozen)" pane shows model/system_prompt preview/custom_instructions/skills/MCP servers; bottom "Thread memory (live)" pane shows `Conversation.session_memory` (summary + key_facts) with a "Clear thread memory" button. When a snapshot references a missing skill slug or removed MCP server id, the snapshot pane shows a "missing dependency" badge but the thread still opens and reads. v2 adds a "skill content drifted since thread start" badge if `SKILL.md` ships an optional `version` field.

---

## Prompt Assembly & Cache Hierarchy

The harness already ships a layered prompt model (`prompts.py:154+`): `system_layer()` (cache-friendly framework) + `session_layer()` (date + memory + skills) + `turn_layer()` (per-turn ephemeral). The plan **adds a fourth tier** — `persona_layer()` — between system and session. Final assembly:

```
system_layer()                 ← framework: tool docs, policies, "you are Nirvana" wrapper
persona_layer(snapshot)        ← NEW: snapshot.system_prompt + snapshot.custom_instructions + skill catalog
session_layer(facts, memory)   ← date + User.memory_facts + Conversation.session_memory
turn_layer(notes)              ← per-turn ephemeral (mostly empty)
```

**Cache hit hierarchy** (Anthropic prompt cache works on prefix; cache breakpoints set at end of `system_layer` and end of `persona_layer`):

| Layer | Stable across | Hits |
|---|---|---|
| `system_layer` | All agents, all threads, all users | Maximum (every request) |
| `persona_layer` | All threads of one agent | High (per-agent reuse) |
| `session_layer` | Turns within one conversation/day | Medium (until date rolls or memory updates) |
| `turn_layer` | Nothing | None expected |

Implementation notes for Phase 3:
- `prompts.py` adds `persona_layer(snapshot)` and **moves skills out of `session_layer` into `persona_layer`** (skills are per-agent identity now, not per-session). `session_layer`'s signature shrinks to `(memory_facts, session_memory)` plus the date.
- The framework system_layer (tool docs, "you are Nirvana", policies) stays unchanged and is **never** replaced by `snapshot.system_prompt` — agent persona is additive, not substitutive.
- `build_system_prompt` keeps its current backward-compat signature so legacy conversations without a snapshot still work; new agent-bound conversations call `persona_layer` directly.
- `Conversation.session_memory` (already shipped, populated end-of-turn by Haiku via `lib/agent/session_memory.py`) flows into `session_layer` as the `session_summary` arg — **zero new wiring**, just pass it in. The existing extractor doesn't care which agent the conversation belongs to; reuse as-is.

---

## Architecture

```
┌─ Frontend ───────────────────────────────────────────────────────────────┐
│                                                                           │
│  /workspace (3-pane)                                                      │
│  ┌──────────┐ ┌────────────────────┐ ┌────────────────┐                  │
│  │ Agents   │ │  Active Thread     │ │ Inspector      │                  │
│  │ [Analyst]│ │                    │ │ ▼ Snapshot     │                  │
│  │ [>Bear]  │ │  Chat stream       │ │   Skills/MCPs  │                  │
│  │ [Macro]  │ │  + attach artifact │ │   Model/Prompt │                  │
│  │ + New    │ │  + SSE events      │ │ ▼ Thread mem   │                  │
│  │          │ │                    │ │   Summary+facts│                  │
│  └──────────┘ └────────────────────┘ └────────────────┘                  │
│                                                                           │
│  /settings/agents  /settings/skills  /settings/mcp  /settings/providers  │
│                                                                           │
├─ Backend ─────────────────────────────────────────────────────────────────┤
│                                                                           │
│  Agent Harness (existing + agent snapshot loader)                         │
│     │  prompts: system → persona(snapshot) → session(memory+session_mem)  │
│     │           → turn ; cache breakpoints at end of system & persona     │
│     ├── Internal Tools Registry (existing builtin_tools.py)               │
│     ├── MCP Tools Registry (per-agent allowlist, loaded at thread start)  │
│     └── Skill Runner (subprocess exec for Claude Skills scripts)          │
│                                                                           │
│  App Data Layer                                                           │
│     ├── lib/providers/{fmp,yfinance,sec_edgar}.py  (Protocol impls)       │
│     ├── lib/market_data.py                          (fallback orchestrator)│
│     └── Settings > Data Providers                   (drag-to-reorder UI)  │
│                                                                           │
│  MCP Subsystem                                                            │
│     ├── lib/mcp/registry.py         (global server registry)              │
│     ├── lib/mcp/stdio_transport.py  (subprocess lifecycle)                │
│     ├── lib/mcp/builtins/{fmp,yfinance,sec_edgar,tavily}.py               │
│     └── Settings > MCP Servers       (add/remove UI)                      │
│                                                                           │
│  Persistence                                                              │
│     ├── SQLite/Postgres: Agent, Thread(=Conversation+snapshot), MCPServer │
│     ├── ~/.nirvana/config.json: provider_chain, API keys, init flags      │
│     └── Filesystem: ~/.nirvana/skills/<slug>/ (SKILL.md + assets)         │
└───────────────────────────────────────────────────────────────────────────┘
```

---

## Key Decisions

| Decision | Choice | Why |
|----------|--------|-----|
| Agent = what? | Persona config (prompt + instructions + model + tools + skills) | Matches Claude Projects / GPTs mental model. Easy to reason about. |
| Thread → agent binding | **Soft** snapshot at creation (prompt/model/selection frozen; skill bodies + MCP schemas resolve at runtime) | Strict freezing requires content hashing + drift UX. Soft matches user mental model and is upgradable later. See "Snapshot Freeze Model". |
| Existing `Conversation` model | Keep name; add `agent_id`, `agent_snapshot`, `snapshot_version`, `title` | Zero rename churn across backend/frontend. `snapshot_version` lets snapshot shape evolve later. |
| Rollout | One big cutover on feature branch | Lower coordination overhead; avoids half-state in main. |
| Skills format | Full Claude Agent Skills spec (SKILL.md + references + scripts) | Future-proof, compatible with existing Claude tooling, supports complex workflows (DCF models, earnings recaps). |
| Skill script runtime | Python subprocess with timeout + memory cap + env whitelist | Skills are user-authored / trusted. Subprocess is simpler than Docker, safer than in-process eval. Reuses the existing `code-executor`-style pattern considered in `2026-03-22-agent-workspace-design.md`. |
| Internal tools scope | Always available; not toggleable | Every agent is an investment assistant; portfolio/watchlist access is table stakes. Reduces config surface. |
| MCP granularity | Server-level per agent (not per-tool) | Simpler UI; matches the "external source" mental model; finer-grained exclusions can come later. |
| MCP transport (v1) | Stdio subprocess only | Largest MCP ecosystem support with smallest security surface. HTTP/SSE deferred. |
| `fmp_mcp.py` fate | Split into `lib/providers/fmp.py` (app uses) + `lib/mcp/builtins/fmp.py` (agents use) | Shared `FMPClient` + keys; clean consumer separation. |
| App fallback trigger | HTTP error / timeout / exception OR empty result | Catches "FMP has no data for tiny-cap" cases. Cost of extra calls on genuine empty is acceptable. |
| Provider config UX | Power-user editable, drag-to-reorder per operation | Sensible defaults out of the box; advanced users can tune. |
| Starter agents | Ship 3-5 (General Analyst default, Macro Strategist, Contrarian Bear, Deep Research, Quick Look) | Users get immediate value; duplicate-and-edit is the easiest path to custom agents. |
| Prompt fields | Two (System Prompt + Custom Instructions) | Clean split between identity (prompt) and behavioral rules (instructions). Concatenated at runtime. |
| Agent editor location | Settings > Agents page (full editor) | Workspace pane stays lean (switch + inspect); editor needs room for long prompts, tool pickers. |
| Attachment flow | Both modes | From watchlist/portfolio: "Analyze" → agent picker → new thread with artifact. Inside thread: "+ attach" → artifact stays with current agent. |

**UX guiding principle:** *App data is reliability-first; agent tools are consent-first.* The "Data Providers" page exists so the watchlist keeps rendering when one source fails — invisible fallback is the win. The "MCP Servers" page exists so the user explicitly grants an agent reach into external services — never auto-fallback. Settings copy must reinforce this distinction so users don't confuse the two surfaces.

---

## Provider Protocol & Empty-Result Heuristics

Provider Protocols defined in `lib/providers/base.py`:

| Protocol | Methods | "Empty" that triggers fallback |
|---|---|---|
| `Quote` | `get_quote(symbol)` | Missing `price`, `price == 0`, or `timestamp` older than today's market open (stale-cache leakage) |
| `History` | `get_history(symbol, start, end, interval)` | Series length 0 for a range that should have ≥ 1 bar (range covers a market day) |
| `Fundamentals` | `get_metrics`, `get_ratios(period)`, `get_income(period)` | Top-level dict empty `{}` or all expected keys null. Genuinely-absent fundamentals (microcaps) will exhaust the chain — that's correct behavior, not a bug. |
| `News` | `get_news(symbol, limit)` | Provider raised; **not** an empty list (legitimately empty for many tickers; fallback would just churn) |
| `Filings` | `get_filings(symbol, form_type, limit)` | Provider raised; **not** an empty list (same reasoning as News) |

`History` is first-class in the protocol set (omitted in the earlier draft). Quote is "current price"; History is "OHLCV over time."

The fallback orchestrator in `lib/market_data.py` walks the chain in order, logging each non-final attempt as `{provider, op, symbol, reason: error|timeout|empty, latency_ms}` to one structured channel. After exhausting the chain it returns the last error or empty result transparently — never invents data.

**Persistence:** provider chains live in `~/.nirvana/config.json` under `provider_chain: {<op>: [<provider>, ...]}`. Reasoning: chains are per-install operational config, not per-user data; this also avoids a Postgres migration if/when cloud mode lands. Per-user chains in cloud mode would be a new schema and a new endpoint.

---

## Custom MCP Server UX (Desktop Considerations)

User-added MCP servers run as stdio subprocesses via `Popen([command, *args], env=...)`. Desktop packaging realities to surface in UI:

- **Resolved executable in test-connection output:** show `shutil.which(command)` (e.g., `/opt/homebrew/bin/uvx`) so users diagnose "command not found" before saving.
- **PATH source:** the sidecar inherits the user shell's `PATH` at app launch. We do *not* re-source `~/.zshrc`. Tools installed under `~/.local/bin`, `~/.cargo/bin`, etc. need to be on `PATH` *when the app starts* — call this out in the "command not found" error.
- **Bundled Python is not exposed.** Custom MCPs use whatever's on `PATH`. Future: a `nirvana mcp run <pkg>` shim using the bundled env (v2).
- **Failure surfaces are distinct.** `Popen` errors (ENOENT, EACCES), JSON-RPC handshake timeout (`list_tools` never returns), and per-tool `call_tool` errors get distinct UI messages; the test-connection button validates the first two only — the third surfaces at chat time.
- **Subprocess lifecycle:** lazy spawn on first tool call per thread, killed on thread close or after 5 min idle. One subprocess per `(server_id, thread_id)` — never shared across threads (avoids state leaks for stateful MCPs).

---

## Target File Layout

```
backend/app/
├── models/
│   ├── agent.py                     NEW — Agent, AgentStarter
│   ├── mcp_server.py                NEW — MCPServer (global registry)
│   ├── conversation.py              MODIFIED — + agent_id, agent_snapshot, snapshot_version (title + session_memory already exist)
│   └── [existing models unchanged]
│
├── routes/
│   ├── agents.py                    NEW — CRUD: /api/agents
│   ├── mcp_servers.py               NEW — /api/mcp-servers (add/list/remove/test)
│   ├── providers.py                 NEW — /api/providers/chain  GET/PUT
│   ├── skills.py                    MODIFIED — reads from ~/.nirvana/skills/
│   ├── chat.py                      MODIFIED — new thread accepts agent_id, snapshots
│   └── [existing routes unchanged]
│
├── lib/
│   ├── providers/                   NEW directory
│   │   ├── base.py                  NEW — Protocol contracts (Quote, News, Fundamentals, Filings)
│   │   ├── fmp.py                   NEW — FMPProvider (extracted from fmp_mcp.py client)
│   │   ├── yfinance.py              NEW — YFinanceProvider
│   │   ├── sec_edgar.py             NEW — SECEdgarProvider (for filings)
│   │   └── registry.py              NEW — ProviderRegistry + user-configurable chain
│   │
│   ├── market_data.py               NEW — fallback orchestrator (replaces direct openbb calls)
│   │
│   ├── mcp/                         NEW directory
│   │   ├── registry.py              NEW — MCPRegistry (global server list)
│   │   ├── stdio_transport.py       NEW — subprocess lifecycle, JSON-RPC framing
│   │   ├── client.py                NEW — MCPClient (list_tools, call_tool)
│   │   └── builtins/
│   │       ├── fmp.py               NEW — wraps providers/fmp.py as MCP
│   │       ├── yfinance.py          NEW — wraps providers/yfinance.py as MCP
│   │       ├── sec_edgar.py         NEW — wraps providers/sec_edgar.py as MCP
│   │       └── tavily.py            NEW — web search MCP wrapper
│   │
│   ├── agent/
│   │   ├── harness.py               MODIFIED — load agent snapshot, assemble per-thread tool set from snapshot.mcp_servers, call persona_layer + pass conversation.session_memory into session_layer
│   │   ├── agent_loader.py          NEW — load agent from DB, build snapshot
│   │   ├── skill_runner.py          NEW — subprocess exec for SKILL scripts
│   │   ├── skills.py                MODIFIED — filesystem-backed, Claude Skills format
│   │   ├── builtin_tools.py         EXISTS — no change (internal tools stay)
│   │   ├── tool_protocol.py         EXISTS — no change
│   │   ├── tool_registry.py         EXISTS — no change
│   │   └── prompts.py               MODIFIED — add persona_layer(snapshot); move skills out of session_layer into persona_layer; session_layer accepts session_memory
│   │
│   ├── fmp_mcp.py                   DELETE (logic moved to providers/ + mcp/builtins/)
│   └── openbb.py                    KEEP (market_data.py calls it as one provider)
│
└── services/
    └── starter_agents.py            NEW — seed default 5 starters on first run

frontend/src/
├── pages/
│   ├── Workspace.jsx                NEW — 3-pane layout
│   ├── AgentHub.jsx                 MODIFIED — redirect to /workspace (or embed)
│   └── Settings.jsx                 MODIFIED — add Agents, Skills, MCP, Providers sub-routes
│
├── components/
│   ├── workspace/
│   │   ├── AgentList.jsx            NEW — left pane
│   │   ├── ThreadView.jsx           NEW — center pane (chat + SSE)
│   │   ├── Inspector.jsx            NEW — right pane (skills/instructions/model)
│   │   └── AttachArtifact.jsx       NEW — picker for attaching watchlist/portfolio
│   │
│   ├── settings/
│   │   ├── AgentsPage.jsx           NEW — list + CRUD
│   │   ├── AgentEditor.jsx          NEW — full editor form
│   │   ├── McpServersPage.jsx       NEW — add/remove/test
│   │   ├── McpServerForm.jsx        NEW — name, command, args, env
│   │   ├── SkillsPage.jsx           NEW — library (list, create, edit, delete)
│   │   ├── SkillEditor.jsx          NEW — Monaco-style editor for SKILL.md + files
│   │   └── ProvidersPage.jsx        NEW — drag-to-reorder per operation
│   │
│   └── [existing components unchanged]
│
├── stores/
│   ├── agentStore.js                NEW — agent list, current agent, CRUD
│   ├── mcpStore.js                  NEW — MCP servers state
│   ├── providerStore.js             NEW — fallback chains state
│   ├── skillStore.js                NEW — skills library state
│   ├── chatStore.js                 MODIFIED — thread creation takes agent_id
│   └── [existing stores unchanged]
│
└── hooks/
    └── useAttachArtifact.js         NEW — wires "Analyze with Agent" flow

~/.nirvana/
├── skills/                          NEW directory (filesystem-backed skills)
│   ├── yield-curve-read/
│   │   ├── SKILL.md                 (YAML frontmatter + markdown)
│   │   ├── references/              (optional markdown/text files)
│   │   └── scripts/                 (optional Python scripts)
│   └── earnings-recap/
│       └── SKILL.md
│
├── config.json                      EXISTS (extend with provider_chain, starter_agents_seeded)
└── nirvana.db                       EXISTS (migration: add agent tables + conversation columns)
```

---

## Phases (single feature branch, one cutover)

### Phase 1 — Provider + MCP Split (backend-only, invisible)

Extract FMP logic from `fmp_mcp.py` into `lib/providers/fmp.py` conforming to `providers/base.py` Protocols (Quote, News, Fundamentals, Filings). Add `lib/providers/yfinance.py` (new), `lib/providers/sec_edgar.py` (new). Create `lib/market_data.py` as the fallback orchestrator with ordered chain + error/empty trigger.

Rewire `app/lib/openbb.py` consumers (`watchlists.py`, `portfolio.py`, `etf.py`, `securities.py`) to call `market_data.py` functions instead of direct OpenBB. Existing `openbb.py` becomes one provider implementation.

Create `lib/mcp/` subsystem: registry, stdio transport, client. Wrap FMP/yf/sec-edgar/tavily as built-in MCP servers that share provider clients.

Delete `lib/fmp_mcp.py`. Update `harness.py` to discover MCP tools via new registry.

**Verifies:** Watchlist/portfolio pages render identically. `/api/providers/chain` returns chain. Agent still calls FMP tools (now via MCP registry).

**Risk note (largest of any phase):** This phase rewires every market data consumer (`watchlists.py`, `portfolio.py`, `etf.py`, `securities.py`) at once. Within the branch (no feature flag merged to main):
- Land `lib/providers/` + `lib/market_data.py` first **without** rewiring consumers; unit-test the orchestrator against fakes.
- Rewire one consumer at a time (`watchlists.py` first — highest visibility), smoke each before moving to the next.
- Keep `lib/openbb.py` registered as one provider through the entire branch; deletion of direct call sites is the *last* commit before review.
- Every fallback trigger logs `{provider, op, symbol, reason, latency_ms}` to one structured channel — a manual smoke session generates a reviewable audit trail.

### Phase 2 — Agent + MCP Models, Routes, Starter Seeding

Add `Agent` model (`id, user_id, name, description, icon, system_prompt, custom_instructions, model, mcp_server_ids, skill_slugs, is_starter, created_at, updated_at`). Add `MCPServer` model (`id, name, command, args_json, env_json, is_builtin, enabled (bool), created_at, updated_at, last_tested_at`).

Add `agent_id` (FK nullable), `agent_snapshot` (JSON nullable), `snapshot_version` (Integer nullable, default 1) columns to `conversations` table via Alembic migration. (`title` and `session_memory` already exist — see `models/conversation.py:18,23`.) **Migration is schema-only — no data seeding.**

Add routes: `/api/agents` (CRUD), `/api/mcp-servers` (CRUD + test-connection), `/api/providers/chain` (GET/PUT). Skills routes updated to read/write filesystem.

Seed starters on **first backend boot** (single source of truth) via `services/starter_agents.py`. Idempotent: keyed on `(user_id, is_starter=True, name)`. Boot order: (1) Alembic, (2) starter seeder, (3) backfill `conversations.agent_id` for any null rows to General Analyst's id (resolved by name lookup, never hardcoded). Each step guarded by a flag in `~/.nirvana/config.json` so re-runs are no-ops. See "Migration & First-Boot Initialization" below.

**Verifies:** `GET /api/agents` returns 5 starters. Creating a custom agent persists and reloads.

### Phase 3 — Harness: Agent Snapshot + Per-Thread Tool Set

Modify `harness.py` so `InvestmentAgent.__init__` accepts `agent_snapshot` (dict, from `Conversation.agent_snapshot`). The snapshot provides `system_prompt`, `custom_instructions`, `model`, `mcp_server_ids`, `skill_slugs`.

At thread start:
- System prompt = `system_layer()` + `persona_layer(snapshot)` + `session_layer(facts, conversation.session_memory)` + `turn_layer(notes)` (see "Prompt Assembly & Cache Hierarchy"). Cache breakpoints set at end of system and end of persona.
- Tool pool = internal tools (always) + MCP tools from each server in `mcp_server_ids`
- Skills loaded from filesystem by slug; names/descriptions injected via `persona_layer` (moved out of `session_layer` so they cache per-agent); bodies loaded on `skill()` tool call

Modify `/api/chat/send` (and new-thread route) to accept `agent_id`, fetch the Agent, snapshot it into the new Conversation, and pass snapshot to harness.

**Conversation → snapshot resolution at thread load:**

| Conversation state | Behavior |
|---|---|
| `agent_snapshot` present | Use it directly. `agent_id` is informational (the agent may have been edited or deleted since). |
| `agent_snapshot` null, `agent_id` present | Legacy / not-yet-snapshotted. Fetch current Agent, snapshot it now, persist back to the row. |
| Both null | Use the General Analyst starter snapshot. Phase 2's boot-time backfill handles existing rows; this branch is a safety net for any that slip through. |

`agent_snapshot` is the runtime source of truth; `agent_id` is a backref for "which agent did this thread come from?" — used by the Inspector for missing-dependency detection (snapshot still works even if the source agent was deleted).

**Verifies:** New thread with Macro Strategist uses Sonnet + its prompt + its MCP servers. Edit Macro Strategist → past threads unchanged; new threads use edits. Delete an agent → its old threads still open and chat (using the snapshot).

### Phase 4 — Skill Runtime (Claude Skills Spec)

Create `lib/agent/skill_runner.py` with `run_script(skill_slug, script_path, args) -> dict`:
- Validates path is within `~/.nirvana/skills/<slug>/`
- Spawns `python <script>` subprocess
- Args passed via stdin JSON; result read from stdout JSON
- Limits: 30s wall-clock timeout, 512MB RSS cap (ulimit), env whitelist (`PATH`, `HOME`, `NIRVANA_DATA_DIR`), 4MB cap on stdin payload (rejected before spawn — anything bigger is a tool, not a skill), 1MB cap on captured stdout, 256KB cap on captured stderr (truncate with `[…truncated]` marker — runaway logging must not pin the harness)
- Captures stderr for error reporting

Extend the `skill()` tool in `builtin_tools.py` to support:
- Return SKILL.md body as before (progressive disclosure continues)
- If SKILL.md frontmatter declares `scripts: [script.py]`, expose those as sub-commands the agent can invoke via a new `skill_exec(slug, script, args)` tool

Update `lib/agent/skills.py` to read from filesystem (`~/.nirvana/skills/`) instead of DB. Migration: existing DB `Skill` rows exported to filesystem on first run, DB table kept as read-through cache (deleted in follow-up once confidence is high).

**Verifies:** Create a `dcf-model` skill with `scripts/dcf.py`; agent calls `skill("dcf-model")` then `skill_exec("dcf-model", "dcf.py", {...})`; subprocess runs within limits.

### Phase 5 — Workspace UI (3-pane)

Replace current `AgentHub.jsx` landing with `Workspace.jsx` at `/workspace`.

Left pane (`AgentList.jsx`): list of user's agents, new-thread button per agent, "+ New Agent" jumps to Settings > Agents editor.

Center pane (`ThreadView.jsx`): wraps existing chat stream component. New features:
- Thread header shows agent name + model + "switch agent creates new thread" hint
- Attach button (`+ attach`) opens `AttachArtifact.jsx` picker (watchlists, portfolio, reports)
- Displays agent_snapshot metadata in a subtle collapsed header

Right pane (`Inspector.jsx`): two visually distinct panels.
- **Snapshot (frozen)** — read-only view of active thread's `agent_snapshot`: model, system_prompt preview, custom_instructions, skills list (names + descriptions), MCP servers enabled. Missing-dependency badge if a referenced skill or MCP server has been deleted.
- **Thread memory (live)** — `Conversation.session_memory` rendered as collapsed summary + expandable key_facts list. "Clear thread memory" button resets the JSON column without deleting the thread. The split makes the freeze contract obvious to users: top is locked, bottom is the thread's growing brain.

Switching agents in left pane → opens new blank thread for that agent (existing thread stays accessible in recent list).

Workspace becomes the default landing route. Keep `/watchlists`, `/portfolio`, etc. with "Analyze with Agent" button that opens an agent-picker modal and creates a new thread with the artifact pre-attached.

### Phase 6 — Settings Pages for Agents / Skills / MCP / Providers

Under `/settings`:
- **Agents** (`AgentsPage.jsx` + `AgentEditor.jsx`) — list, duplicate, delete, edit (two fields: system prompt + custom instructions; model picker; MCP server multi-select; skill multi-select; icon). Edits bump `updated_at`.
- **Skills** (`SkillsPage.jsx` + `SkillEditor.jsx`) — list, create, edit SKILL.md (frontmatter form + markdown body), browse references/scripts. Scripts viewable; editable in v1 with a warning.
- **MCP Servers** (`McpServersPage.jsx` + `McpServerForm.jsx`) — list built-ins (toggleable), add custom (name, command, args[], env{}), test connection button (starts subprocess, calls `list_tools`, displays result, kills).
- **Data Providers** (`ProvidersPage.jsx`) — per-operation drag-to-reorder (Quote, History, Fundamentals, News, Filings). Uses `@dnd-kit/sortable` (already in frontend deps).

### Phase 7 — Attachment Flow + Starter Polish

"Analyze with Agent" buttons on:
- Watchlist detail page (`WatchlistDetail.jsx`)
- Portfolio page (`Portfolio.jsx`)
- ETF dashboard (`ETFDashboard.jsx`)

Each opens a modal agent picker, creates a new Conversation with the agent snapshot + a first system-role message that includes the artifact payload (e.g., watchlist items as structured JSON), and navigates to `/workspace` with that thread active.

Inside a thread, `+ attach` button in the input bar opens the same picker (watchlists / portfolio / saved reports) and prepends an artifact to the next user turn.

Polish starters: finalize system prompts for General Analyst, Macro Strategist, Contrarian Bear, Deep Research, Quick Look. Ship curated skills: `research-stock` (existing), `yield-curve-read`, `earnings-recap`, `bear-case`, `quick-quote`.

---

## Existing Code to Reuse

| Need | Reuse |
|---|---|
| Tool protocol, registry, handlers | `app/lib/agent/tool_protocol.py`, `tool_registry.py` — no changes. `builtin_tools.py` extended in Phase 4 (`skill()` script support, new `skill_exec()` tool). |
| Circuit breaker, iteration cap | `app/lib/agent/breaker_box.py` (per-concern breakers, replaced single `circuit_breaker.py`) — no changes |
| Layered prompt assembly | `app/lib/agent/prompts.py:154+` (`system_layer`/`session_layer`/`turn_layer`) — extended in Phase 3 with new `persona_layer` |
| Session memory (Haiku-extracted) | `app/lib/agent/session_memory.py` + `Conversation.session_memory` column — no changes; harness already calls extractor end-of-turn (`f4ea50a`) |
| Tiered context compaction | `app/lib/agent/compaction.py` — no changes; runs in harness before prompt assembly |
| State patches from write tools | `app/lib/agent/state_log.py`, `state_patch.py` — no changes; agent-workspace inherits the audit trail |
| Tool execution & adaptation | `app/lib/agent/tool_executor.py`, `tool_adapter.py`, `permissions.py`, `scratchpad.py`, `market_envelope.py` — no changes |
| Pending action / write confirmation | `app/models/pending_action.py` + `services/action_executor.py` — no changes |
| Streaming SSE in chat | `app/routes/chat.py` — extend payload, not replace |
| FMP HTTP client logic | Currently in `fmp_mcp.py` — extract to `lib/providers/fmp.py` |
| Existing `skills.py` DB + system_skills dir | `app/lib/agent/skills.py` — rewire to filesystem; keep `SkillManager` interface |
| Drag-to-reorder | `@dnd-kit/sortable` (already in `frontend/package.json`) |
| Monaco-style editor for SKILL.md | Add `@monaco-editor/react` (new dep) |
| Chat store SSE event handling | `frontend/src/stores/chatStore.js` — extend for agent_snapshot metadata |
| aiContextStore | `frontend/src/stores/aiContextStore.js` — reuse for artifact attachment context |

---

## Migration & First-Boot Initialization

**Single source of truth for data: boot-time initializer. Alembic touches schema only.**

Alembic migration `XXXX_agent_workspace.py` — schema only, no data:
1. Create `agents` table
2. Create `mcp_servers` table
3. Add columns to `conversations`: `agent_id` (FK nullable), `agent_snapshot` (JSON nullable), `snapshot_version` (Integer nullable). `title` and `session_memory` columns already exist from prior migrations — do not re-add.

First-boot initializer runs in app startup, after Alembic, before serving requests. Each step is idempotent and individually flagged in `~/.nirvana/config.json` so a missing flag falls back to the natural-key check (re-run is still a no-op):

1. **`starter_agents_seeded`** — seed 5 starter agents via `services/starter_agents.py`, keyed on `(user_id, is_starter=True, name)`.
2. **`conversations_backfilled`** — for each `Conversation` with `agent_id IS NULL`, set `agent_id` = General Analyst's id (looked up by name, never hardcoded).
3. **`mcp_builtins_registered`** — register fmp, yfinance, sec-edgar, tavily as `is_builtin=True`. `enabled=True` for any whose required API key is present in config; `enabled=False` otherwise (user flips after adding the key in Settings).
4. **`skills_exported_from_db`** — if the legacy `Skill` table has rows, export each to `~/.nirvana/skills/<slug>/SKILL.md`. The DB table is kept as a read-through cache for one release, then dropped in a follow-up migration.

Why this structure: the migration runs once per database; the initializer runs on every boot. Putting seeding in the initializer means a fresh dev DB and a re-installed desktop app go through the same code path with the same starters.

---

## Attachment Storage & Limits

Attachments (watchlists, portfolio snapshots, saved reports) persist as message rows, not a separate artifact table:

- New `messages.role` value: `attachment`
- `messages.content` is structured JSON: `{kind: "watchlist"|"portfolio"|"report", ref_id: <source row id>, payload: {...}}`
- Harness assembles attachments by formatting them as a system-prefix on the next user turn (model sees them as context, not as a separate user message)
- Size cap: 256KB per attachment payload after JSON-serialization. Larger payloads (e.g., 500-row portfolio history) get summarized via a deterministic preprocessor (top-N + aggregates) before persistence
- No redaction in v1 — single-user desktop app, all data is the user's own. Multi-user / cloud will need its own redaction design

Resolves Open Question #2.

---

## Out of Scope (explicit deferrals)

- HTTP/SSE MCP transports — v2
- Tool-level (not server-level) MCP allowlist — v2
- Multi-agent delegation / subagents — v3
- Programmatic Tool Calling (sandboxed code gen like LangAlpha PTC) — not pursuing on desktop
- Artifact pinning / dashboard (from `2026-03-22-agent-workspace-design.md`) — parallel, independent track
- Git-backed skill versioning — v2
- Remote workspace sync — v3
- Skill marketplace / export / import — v3

---

## Verification Plan

Backend:
- `pytest backend/tests/` green, including new tests for:
  - `test_providers_fallback.py` — fallback triggers on error AND empty
  - `test_mcp_registry.py` — stdio subprocess lifecycle, list_tools, call_tool
  - `test_agent_snapshot.py` — thread creation snapshots agent, edits don't mutate past threads
  - `test_persona_layer.py` — `persona_layer(snapshot)` returns stable string for an unchanged snapshot; cache breakpoints land at end of system and end of persona; framework `system_layer` is never replaced by `snapshot.system_prompt`
  - `test_session_memory_in_session_layer.py` — `Conversation.session_memory` flows into `session_layer` on next turn; clearing it from the Inspector resets the column without touching messages
  - `test_skill_runner.py` — subprocess timeout, memory cap, path traversal blocked
  - `test_starter_seeder.py` — idempotent seeding

Frontend:
- `cd frontend && npm run lint && npm test` green
- Manual smoke: create new agent, start thread, send message, attach watchlist, verify snapshot in inspector
- Manual smoke: edit an agent's prompt, start new thread (uses edit), reopen old thread (uses original snapshot)
- Manual smoke: drag-reorder providers in Settings, watchlist page still loads quotes

End-to-end:
- Start Tauri dev (`cd frontend && npx tauri dev`)
- First run: 5 starters appear, 4 built-in MCPs listed (fmp/yf/sec/tavily enabled per key presence)
- Create "Macro Strategist" from scratch with yield-curve skill + fmp MCP; send "read the curve"; verify skill loaded, subprocess ran, output streamed
- Force provider failure (invalid FMP key): watchlist still loads via yfinance fallback (observable in logs)
- Add a custom MCP server (e.g., filesystem MCP): test connection succeeds, tools show in agent editor, attach to an agent, verify agent calls it

---

## Open Questions to Resolve During Build

1. ~~Should skill scripts receive the DB session or only pre-fetched data via stdin?~~ — **resolved: stdin-only, stateless subprocess.** Agent gathers data via tools and passes it in; skill computes a pure transformation; agent persists results via existing write tools (which route through `PendingAction`). No auth plumbing into subprocesses, no leaked DB handles, skills stay portable and testable.
2. ~~Artifact attachment representation~~ — **resolved in "Attachment Storage & Limits" above.**
3. ~~Agent icon — emoji picker or icon set?~~ — **resolved: single Unicode emoji, no uploads.** `Agent.icon` stores one grapheme cluster string; editor uses a simple emoji picker; no image storage path to maintain. Curated icon set is a v2 polish.
4. ~~Conversation title — agent-generated after first turn, or user-editable?~~ — **resolved: both.** Auto-generated on first assistant response via `MEMORY_EXTRACTION_MODEL` (Haiku) — same path as session_memory extraction, runs end-of-first-turn. The titler only runs when `title IS NULL`, so any user rename (sets non-null) implicitly locks the title — no extra column needed. Header shows "New chat with {agent.name}" until the first turn lands.

---

## Success Criteria

1. A user with zero config can start the app, click "General Analyst", attach their watchlist, and get useful research streamed back.
2. A power user can create "Macro Strategist" with Sonnet + yield-curve skill + fmp+sec MCPs + tight instructions, and threads with that agent are noticeably different in tone/focus from threads with "Contrarian Bear".
3. Editing "Macro Strategist" does not change the replay of any past thread.
4. If FMP rate-limits or returns empty, watchlist quotes continue to render via yfinance — invisibly.
5. Adding a user-provided stdio MCP (e.g., `uvx mcp-server-git`) takes under a minute from Settings and exposes new tools to the chosen agent on next thread start.
6. **Deletion resilience.** Removing an MCP server or deleting a skill referenced by an old thread does not break opening or reading that thread. The Inspector shows a "missing dependency" badge; new turns can still happen with the missing tool/skill simply unavailable.
7. **Offline behavior.** With no network: app launches, prior conversations are readable, watchlists/portfolio render from cached quotes (with a stale-data badge if older than 1h), and any agent turn that needs network produces a clear "this provider needs network" error rather than hanging.
8. **Verification observability.** A single structured log channel records every provider fallback (`{provider, op, symbol, reason, latency_ms}`); regressions diagnosed without code changes.

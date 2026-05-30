# Agent Workspace — Investment Research Platform (Revised)

**Date:** 2026-05-05
**Status:** Phases 1, 2, 4, 5, 6, 7 complete (2026-05-29). Phase 3 (MCP) deliberately deferred — see revision note 2026-05-17.
**Branch:** `feature/agent-workspace` (Phase 1) + `feature/agent-workspace-files` (Phase 2) merged to `main`; Phases 4–7 on `feature/agent-workspace-shell` pending PR.
**Supersedes:** `2026-04-23-agent-workspace.md` (substantially rearchitected)
**Origin:** Interview-driven redesign 2026-05-03 to 2026-05-05

---

## Revision history

- **2026-05-17 — MCP deferred, Skills/Agents/Custom Instructions prioritized.** Phase 3 (MCP subsystem) is moved out of the critical path; the priority sequence becomes Phase 1 → Phase 2 → **Phase 4** → Phase 5 / Phase 6 → Phase 3 → Phase 7. Rationale: Skills + Agents + Custom Instructions are the user-facing surface that turns the file-backed config from Phase 2 into a felt feature. MCP infrastructure (stdio subprocess lifecycle, JSON-RPC framing, Tavily key) is real engineering with no user-visible payoff until UI ships, so it's cheaper to land the user-facing slice first. Built-in tools continue to flow through the existing `app/lib/agent/builtin_tools.py` registry until Phase 3 lands.
- **2026-05-17 — Phase 1 + Phase 2 merged to `main`** (PRs #9, #10). Phase 1: yfinance + SEC EDGAR providers, single-point envelope, FMP/OpenBB stack removed. Phase 2: `app/lib/files/` loaders, `/api/files/<kind>/<slug>` routes, conversation composition columns (`agent_slug`, `skill_slugs`, `mcp_server_slugs`, `custom_instruction_slugs`, `model`), starter content seeder, legacy DB→FS skill migration, and `ensure_sqlite_columns()` patcher so existing desktop installs gain new nullable columns on next boot.
- **2026-05-20 — Phase 4 merged to `main`** (PR #11, commit `6837454`). Harness reads composition cols per turn, loads agent body → `persona_layer`, custom-instruction bodies → `session_layer`, ships file-backed `skill(slug)` tool. `mcp_server_slugs` is persisted but ignored (Phase 3 still deferred).
- **2026-05-21 — Phase 5 sidebar slice landed** on `feature/agent-workspace-shell`. `LeftSidebar` rewritten to the spec (New chat / Search / Pinned-placeholder / Recents-10 / Dashboards / four file folders / user popover); `CommandPalette` open state lifted into `layoutStore` so the sidebar Search button opens it; new `filesStore` fetches the four file kinds for sidebar display. Right-click pin gesture and file-editor route are still pending Phase 5 sub-slices.
- **2026-05-21 — Phase 5 Configure-tools modal landed**. `ConfigureToolsModal` (Skills + Custom Instructions multi-select, MCP section disabled with "Coming soon" tag per Phase 3 deferral) replaces the disabled Tools chip placeholder. `chatStore` now persists `selectedSkills` / `selectedInstructions` to localStorage, threads them through `sendMessage`, seeds them from the conversation row in `selectConversation`, and auto-fills agent `default_*` lists when a new agent is picked. `GET /api/files/agents` now returns `default_skills` / `default_custom_instructions` / `default_mcp_servers` so the frontend can derive defaults without a per-click fetch.
- **2026-05-22 — Phase 5 closeout landed** on `feature/agent-workspace-shell`. Right-click pin gesture: new `pinsStore` (localStorage `nirvana_pinned`), shadcn `context-menu` primitive wrapping `@radix-ui/react-context-menu`, threads + files pinnable via right-click → "Pin"/"Unpin", Pinned section in sidebar renders pinned items above Recents and silently drops stale references. Thread-memory drawer: new `routes/memory.py` (`GET /api/memory/conversations/{id}` returns `{session_memory, facts}`; `DELETE /api/memory/conversations/{id}/session-memory`; `DELETE /api/memory/facts/{id}` — all ownership-checked), new `ThreadMemoryDrawer` (right-anchored 360px panel, read-only view + per-fact delete + clear-session button), wired behind the existing TopBar's "Memory" button (replaces the dead right-rail toggle). `layoutStore` gains `memoryDrawerOpen` state.
- **2026-05-27 — Phase 6 (file editor) landed** on `feature/agent-workspace-shell` (commit `b45b1eb`). Monaco lazy-loaded `FileEditor` at `/files/:kind/:slug` with frontmatter-aware `.md`, `.json`, and `.py` modes; CRUD context menu (New / Rename / Duplicate / Delete); explicit Cmd+S save with dirty indicator and nav guards; backend `read_text`/`save_text` per file kind so the editor round-trips raw text (preserves whitespace/comments).
- **2026-05-27 — Phase 7 slice A (settings backend) landed** (commit `d96a25c`). `routes/settings.py` gains `/permissions` (GET/PUT) and `/reset-starters` (POST); `routes/memory.py` gains `DELETE /facts` for bulk wipe. All ownership-checked.
- **2026-05-29 — Phase 7 slices B + C landed** (commits `5094fb4`, `ad6a51e`). Slice B: `Settings.jsx` split into a sub-nav layout + six sub-pages (`ApiKeys`/`Permissions`/`Privacy`/`Defaults`/`Appearance`/`About`); new `themeStore` applies stored theme + density on boot and listens to OS theme changes; `OnboardingWizard` drops the FMP step. Slice C: `SendToAIButton` calls `clearMessages()` before navigate+send so dashboard snapshots always land in a fresh thread; optimistic user message carries `metadata.component_context`; new `AttachmentChip` renders the snapshot as an expandable pill in both `MessageBlock` (canvas) and `ChatMessageList` (chat view). Starter content (5 agents + 5 skills + 4 custom instructions + 3 MCP files) verified end-to-end via the seed → loader path; the previously hand-authored files all parse via `parse_frontmatter` and load through their kind-specific loaders. **All phases except Phase 3 (deferred) are now complete.**

---

## What changed from the 2026-04-23 plan

The earlier plan defined:

1. Agents/MCP servers as DB rows; conversations bound to a frozen JSON snapshot of that row.
2. App data layer with FMP→yfinance→… fallback chains, OpenBB SDK as the orchestration layer.
3. A 3-pane workspace (AgentList | ThreadView | Inspector) with strict separation.
4. Skill scripts run as subprocess with rlimit/env-whitelist hardening.
5. Per-agent skills/MCPs baked into agent definition.

After interrogation, every one of those was simplified or rejected. The replacements:

1. **Files are source of truth.** Agents, skills, custom instructions, MCP servers all live as files under `~/.nirvana/`. DB stores conversations only.
2. **No FMP, no OpenBB.** App data layer = yfinance + sec_edgar. Real-time quotes deferred to a future broker-API effort (IBKR + Zerodha Kite).
3. **Live composition, no snapshot.** Conversations carry mutable composition columns (`agent_slug`, `skill_slugs`, `mcp_server_slugs`, `custom_instruction_slugs`, `model`). Edit the agent file → next turn picks it up. Switch agent on an existing thread → next turn uses the new agent.
4. **Sidebar + center shell** (Claude-Desktop-style), no persistent right rail. File click → editor; thread click → chat.
5. **Markdown-only skills, no execution sandbox.** Skills are prompts loaded by a `skill(slug)` tool (SkillTool model from `claude-code-internals`). If a skill needs to run code, the SKILL.md instructs the agent to use existing tools (Bash, providers, internal tools) — no separate Python REPL.
6. **Hybrid composition picker:** inline chips for agent + model, modal for skills/MCPs/instructions.

---

## Locked Mental Model

| Concept | Definition |
|---|---|
| **Agent** | Markdown file at `~/.nirvana/agents/<slug>.md` — frontmatter (`name`, `description`, `icon`, `model`, `default_skills`, `default_mcp_servers`, `default_custom_instructions`); body is the system prompt. |
| **Skill** | Directory at `~/.nirvana/skills/<slug>/` containing `SKILL.md` (frontmatter + markdown body) and optional `references/` + `scripts/` subdirs. SKILL.md body is loaded as prompt by the `skill(slug)` tool — no execution sandbox. If the skill body tells the agent to read a reference or run a script, the agent uses existing tools (Read, Bash) under the normal permission pipeline. |
| **Custom Instruction** | Markdown file at `~/.nirvana/custom-instructions/<slug>.md` — frontmatter (`name`, `description`); body is the instruction text. Reusable across agents and threads. |
| **MCP Server** | JSON file at `~/.nirvana/mcp-servers/<slug>.json` declaring transport (`in-process` for built-ins; `stdio` for user-added) and execution details. |
| **Internal tool** | Python function acting on Nirvana's own state (watchlist, portfolio, monitors). Always available to every agent; not toggleable. Write-classified tools route through the existing `PendingAction` confirmation flow. |
| **Thread (= Conversation)** | DB row binding a chat session to a *live* composition. Editing the composition mid-thread is allowed; next turn uses the new state. |
| **Composition** | The resolved set `{agent_slug, model, skill_slugs[], mcp_server_slugs[], custom_instruction_slugs[]}`. Shown as inline chips when composing; mutable for the life of the thread. |
| **Provider** | Module implementing a data Protocol (Quote, History, Fundamentals, News, Filings) — `lib/providers/{yfinance,sec_edgar}.py`. Used by app data layer and wrapped as built-in MCP for agent consumption. |
| **Sidebar shell** | Persistent left sidebar + polymorphic center pane. Sidebar holds: New chat, Search, Pinned, Recents, Dashboards group, four file folders, user info. Center pane = chat composer / chat stream / file editor depending on selection. |

---

## Live Composition Model (replaces Snapshot Freeze)

`conversations` table gains four nullable columns:

```
agent_slug                  TEXT NULL
skill_slugs                 JSON NULL    -- ["yield-curve-read", ...]
mcp_server_slugs            JSON NULL
custom_instruction_slugs    JSON NULL
```

(`title`, `model`, `session_memory` already exist.)

**Each turn rebuilds the prompt by reading the current files.** No `agent_snapshot` JSON; no `snapshot_version`. Edits propagate. The user can switch agent or tools on an existing thread; the chip row stays editable for the life of the thread.

**Resolution semantics:**

| Conversation state | Behavior |
|---|---|
| `agent_slug` set, file present | Load + use. |
| `agent_slug` set, file missing | Chip shows "[unknown]"; new turns blocked until user re-picks. Past messages still render. |
| `agent_slug` null (legacy threads or "no agent" mode) | **Plain LLM call.** Prompt is `system_layer → user_layer → session_layer → turn_layer` — no persona, no skill catalog, no MCP catalog. Internal tools still available. Composer remains usable; user can pick an agent any time. |
| Skill / MCP / instruction slug references missing file | Drop from the live catalog; no badge needed (the agent simply doesn't see the missing tool). |

**Mid-stream composition edits:** if the user changes any chip while a turn is streaming, the in-flight turn finishes with the old composition; the next turn picks up the new one. No mid-turn swap.

**Why no freeze:** the user revisits past threads infrequently (markets change daily) and often wants to re-run with a different agent or skill. Freezing creates a "thread is using stale config" UX problem we'd then have to surface and resolve. Live model matches actual usage and removes ~half of the original plan's data surface.

**Reproducibility cost:** "What did Macro Strategist say last week?" is preserved — past assistant messages are immutable in the transcript. "What would Macro Strategist say *now* if I sent that question again?" picks up edits — which is what the user wants.

---

## Prompt Assembly & Cache Hierarchy

Five-tier layered model with three explicit cache breakpoints:

```
system_layer()                       ← framework: tool docs, policies
persona_layer(agent_body, skill_catalog)
                                     ← per-agent identity (skills moved here from session)
user_layer(memory_facts)             ← NEW: per-user identity (memory_facts cached separately)
session_layer(date, custom_instruction_bodies, session_memory)
                                     ← per-conversation churn (CIs live here — they're per-thread, mutable)
turn_layer(notes)                    ← ephemeral
```

| Layer | Stable across | Cache hit |
|---|---|---|
| `system_layer` | All agents, all threads, all users | Maximum |
| `persona_layer` | All threads of one agent (until file edit) | High |
| `user_layer` | All conversations of one user | High |
| `session_layer` | Within one conversation between CI/memory edits | Medium |
| `turn_layer` | Nothing | None expected |

**Implementation deltas in `prompts.py`:**
- Add `persona_layer(agent_body, skill_catalog)`. Skills move out of `session_layer`.
- Add `user_layer(memory_facts)`. `memory_facts` move out of `session_layer`.
- `session_layer(date, custom_instruction_bodies, session_memory)` — date, attached CIs (per-thread, mutable), and session_memory.
- Cache breakpoints set at end of `system_layer`, `persona_layer`, and `user_layer` (3 explicit + implicit final = 4, within Anthropic's `cache_control` budget).
- `build_system_prompt` keeps its current backward-compat signature; new agent-bound conversations call `persona_layer` + `user_layer` directly.
- **Agent-less path** (`agent_slug` is null): skip `persona_layer` entirely. Prompt assembly is `system → user → session → turn`. Used by legacy threads pre-migration and by users who explicitly want a plain LLM with no agent persona.

**Model fallback (silent):**
- Snapshot doesn't exist anymore; harness reads `conversation.model` (or `agent.frontmatter.model` if conversation override is null).
- If model not in `MODEL_REGISTRY` or no API key, fall back silently to `DEFAULT_MODEL` (current behavior at `harness.py:61`). No SSE event, no Inspector banner — user picked simplicity.

---

## App Data Layer (yfinance + sec_edgar only)

Provider Protocols in `lib/providers/base.py`:

| Protocol | Methods | Provider |
|---|---|---|
| `Quote` | `get_quote(symbol)` | yfinance (delayed) |
| `History` | `get_history(symbol, start, end, interval)` | yfinance |
| `Fundamentals` | `get_metrics`, `get_ratios(period)`, `get_income(period)` | yfinance |
| `News` | `get_news(symbol, limit)` | yfinance |
| `Filings` | `get_filings(symbol, form_type, limit)` | sec_edgar |

**Fallback orchestrator** (`lib/market_data.py`) walks ordered chains in `~/.nirvana/config.json` under `provider_chain: {<op>: [<provider>, ...]}`. Triggers on HTTP error / timeout / exception OR empty result. v1 chains are 1-deep; the orchestrator pays its way the moment a user adds a second provider.

**Envelope wrapping happens here, and only here.** Providers return raw protocol objects; `lib/market_data.py` wraps every successful or failed call with the market envelope (`source`, `fetched_at`, `is_stale`, `ttl`, error metadata). Routes and tool handlers consume already-wrapped results — they never call `wrap_market_result(...)` themselves. Single point of truth means provenance and staleness can never diverge between the agent's view and the dashboard's view.

**Real-time pricing is deferred** to a future broker-API effort (IBKR + Zerodha Kite). Yahoo Finance quotes are 15-minute delayed for US equities; the existing `market_envelope.is_stale` flag surfaces this — product copy and any "live" badges need a sweep.

**Removals from current code:**
- `lib/openbb.py` — DELETE (1381 lines)
- `lib/fmp_mcp.py` — DELETE
- `app/main.py::configure_openbb()` — REMOVE startup hook
- `~/.openbb_platform/user_settings.json` write — REMOVE
- "FMP plan constraints" section in `CLAUDE.md` — REMOVE
- OpenBB SDK from `requirements.txt`

**Feature drops (option A — clean cut, no yfinance equivalent).** These routes and the components that consume them are removed in Phase 1:

| Backend route | Frontend consumer | Reason |
|---|---|---|
| `GET /api/securities/{symbol}/analyst` | `components/AnalystCoverage.jsx` | analyst buy/hold/sell counts — yfinance data is sparse/unreliable |
| `GET /api/securities/{symbol}/valuation` | `components/ValuationChart.jsx` | historical PE/PB ratios — no yfinance equivalent |
| `GET /api/market/movers` (whole `routes/market.py`) | `pages/Discover.jsx` movers tab | top gainers/losers — no yfinance equivalent |
| `GET /api/market/calendar` | `components/CalendarWidget.jsx` | market-wide earnings calendar — no yfinance equivalent |
| `estimates` field on `GET /api/securities/{symbol}` | `components/EstimatesBadge.jsx`, `StockRow.jsx` field reference | analyst price targets / EPS forecasts |

`routes/market.py` is deleted entirely (the only two handlers are movers + calendar). `routes/securities.py` keeps quote/history/ohlcv/performance/fundamentals/earnings/insider-trades. Discover page survives but loses the movers tab and CalendarWidget — UI to be slimmed in the same phase.

Net effect: the agent loop is unaffected (agent tools only use `get_quote`, `get_history`, `get_ma_200`, plus sec_edgar Form 4 — all preserved). The feature loss is dashboard-side only.

DuckDB cache (`market_cache.py`) stays; rows re-keyed by `(symbol, op, source='yfinance')`.

---

## MCP Subsystem

User-facing concept: "MCP server" = a toggleable source of external tools, picked per-thread. Implementation splits transport:

| Transport | Used by | Spawn |
|---|---|---|
| `in-process` | Built-ins (`yfinance`, `sec_edgar`, `tavily`) | Direct module dispatch — share provider clients with the app data layer |
| `stdio` | User-added (npm/uvx packages, custom servers) | `Popen([command, *args], env=...)`, JSON-RPC over pipes |

**Built-in MCPs ship as files** in `~/.nirvana/mcp-servers/` (seeded on first boot from `backend/data/starter_mcp-servers/`) so they're visible/togglable in the editor:

```json
{
  "name": "yfinance",
  "description": "Yahoo Finance — delayed quotes, history, fundamentals",
  "transport": "in-process",
  "module": "app.lib.mcp.builtins.yfinance",
  "is_builtin": true,
  "enabled": true
}
```

User-added stdio MCP file shape:

```json
{
  "name": "filesystem-mcp",
  "description": "Local filesystem access",
  "transport": "stdio",
  "command": "uvx",
  "args": ["mcp-server-filesystem", "/Users/mk/Documents"],
  "env": {},
  "is_builtin": false,
  "enabled": true
}
```

**Stdio subprocess lifecycle:** lazy spawn on first tool call per `(server_slug, conversation_id)`, killed on conversation close or after 5 min idle. Per-conversation isolation prevents state leaks for stateful MCPs at the cost of higher process count under heavy concurrent use; acceptable for v1.

**Test-connection** (`POST /api/mcp-servers/<slug>/test`): for stdio MCPs, spawns the subprocess, calls `list_tools`, displays the tool list, kills. For in-process MCPs, calls the module's `list_tools` synchronously.

**Custom MCP UX surfaces** in editor: resolved executable (`shutil.which(command)`), distinct error classes for `Popen` errors (ENOENT/EACCES), JSON-RPC handshake timeout, and per-tool `call_tool` errors (the third only surfaces at chat time).

---

## Skill Loading & Invocation (SkillTool model)

Mirrors the architecture in `claude-code-internals/src/tools/SkillTool/` — skills are markdown-only, no code execution sandbox.

**Catalog injection.** On every turn, `persona_layer` lists the available skills (slug + description) so the model knows what's invocable. The skill body is *not* in the prefix — only the catalog.

**`skill(slug)` tool.** Single tool. Loads `~/.nirvana/skills/<slug>/SKILL.md`, parses frontmatter, and injects the markdown body into the conversation as the tool result. The body is a prompt — workflow steps, checklists, queries the agent should run, references to other tools (Bash, internal tools, MCP tools). The model proceeds following those instructions; the harness does not "execute" anything special.

**No `skill_exec`, no Python REPL.** If a skill needs to run code, the SKILL.md tells the agent to call existing tools (e.g., the Bash tool, the data-provider tools). All skill-driven work routes through the normal tool loop and the existing permission pipeline. There is nothing to sandbox because there is no separate execution path.

**Optional `references/` and `scripts/` subdirs.** A skill directory may contain reference docs and helper scripts the SKILL.md tells the agent to read or run via Bash. v1 ships markdown-only starters; the directory shape is forward-compatible if a future skill author wants to reference scripts.

**Frontmatter (v1):** `name`, `description`. v2 may add `model` / `effort` overrides as in claude-code-internals; deferred for now.

**Why this is simpler:** no AST allowlist, no worker thread, no `tracemalloc`, no `PyThreadState_SetAsyncExc`, no per-call namespace bookkeeping, no honest-trade-offs caveats. Skills are prompts. The agent already has tools. Composing them is the model's job.

---

## UI Architecture

```
┌─ Workspace.jsx (/) ─────────────────────────────────────────────────────────┐
│                                                                              │
│  ┌─ Sidebar (persistent) ─────────────┐  ┌─ Center pane (polymorphic) ─────┐│
│  │  + New chat                        │  │                                ││
│  │  🔍 Search                         │  │  Default: chat composer        ││
│  │  ─────                             │  │    (greeting + input box       ││
│  │  📌 Pinned                         │  │     + chip row)                ││
│  │  💬 Recents (10)  View all →       │  │                                ││
│  │  ─────                             │  │  Thread selected: chat stream  ││
│  │  📊 Dashboards                     │  │    (CanvasStream renders       ││
│  │     Watchlists · Portfolio         │  │     typed blocks; RunSteps     ││
│  │     ETFs · Discover                │  │     inline)                    ││
│  │  ─────                             │  │                                ││
│  │  📁 Agents                         │  │  File clicked: Monaco editor   ││
│  │  📁 Skills                         │  │    (.md / .json / .py)         ││
│  │  📁 Custom Instructions            │  │                                ││
│  │  📁 MCP Servers                    │  │  Dashboard route: existing     ││
│  │  ─────                             │  │    page renders inline         ││
│  │  user info ▾  (→ Settings)         │  │                                ││
│  └────────────────────────────────────┘  └────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────────────────┘
```

**No persistent right rail.** Thread memory accessible via a chat-header drawer button.

**Composition picker (hybrid):**
- **Inline chips** in the composer footer for the light dimensions:
  ```
  [Macro Strategist ▾]   [Sonnet 4.6 ▾]   [Configure tools ▾]
  ```
- **"Configure tools" modal** for the heavy dimensions: skills, MCPs, custom instructions (multi-select with search; pre-checked from agent frontmatter defaults).
- Composition state lives in `chatStore` until first send, then writes to the conversation's composition columns. **Chips remain editable for the life of the thread** (live composition).

**Agent-suggests-defaults:** picking "Macro Strategist" auto-fills skills/MCPs/instructions from `agent.frontmatter.default_*`. User can add/remove freely; swapping the agent prompts confirm if the user has already adjusted defaults.

**Existing dashboards (`/watchlists`, `/portfolio`, `/etf`, `/discover`)** keep their `<Routes>` entries but render *inside* the workspace shell's center pane. "Send to AI" buttons (already implemented via `useAISerializable.js`) push artifact JSON into `aiContextStore` for prepending to the next user turn.

**File editor (Monaco, lazy-loaded):**
- `.md` — markdown mode + frontmatter YAML highlight + split-view preview toggle.
- `.json` — JSON mode + schema validation; form view (top) + raw JSON (bottom).
- `.py` — Python syntax highlight; no execution from editor.
- Built-in MCP files: `enabled` toggleable; `module`/`transport` fields read-only with banner.
- Explicit Cmd+S save with dirty indicator (`●`); navigation guards if dirty.
- After save: backend file watcher invalidates relevant caches (skill catalog, MCP respawn if config changed).
- Sidebar context menu: New / Rename / Duplicate / Delete; "New" creates from a starter template.

---

## Settings Page

Route: `/settings`, renders inside the workspace shell's center pane.
Entry: bottom-left user info popover → "Settings" link.

Sub-pages:
- **API Keys** — Anthropic, OpenAI, Google, Groq, Tavily. Masked inputs; stored in `~/.nirvana/config.json`.
- **Permissions** — per-tool Allow/Ask/Deny (current `~/.nirvana/config.json::permissions` shape).
- **Privacy & Memory** — toggle `ai_memory_enabled`; "Clear all memory facts".
- **Model Defaults** — fallback model when an agent file omits `model`.
- **Appearance** — theme, density.
- **About** — version; "Reset to factory starters" button.

API keys are config-only — not exposed as files in the editor. Secrets shouldn't live where users casually share screenshots.

---

## Target File Layout

```
backend/app/
├── models/
│   └── conversation.py              MODIFIED — + agent_slug, skill_slugs (JSON),
│                                                 mcp_server_slugs (JSON),
│                                                 custom_instruction_slugs (JSON)
│
├── routes/
│   ├── files.py                     NEW — /api/files/<kind>/<slug> CRUD
│   ├── mcp_servers.py               NEW — /api/mcp-servers/<slug>/test
│   ├── providers.py                 NEW — /api/providers/chain GET/PUT
│   ├── skills.py                    MODIFIED — reads from ~/.nirvana/skills/
│   ├── chat.py                      MODIFIED — accepts composition cols, no snapshot
│   └── [existing routes unchanged]
│
├── lib/
│   ├── providers/                   NEW
│   │   ├── base.py                  Protocol contracts
│   │   ├── yfinance.py              YFinanceProvider
│   │   ├── sec_edgar.py             SECEdgarProvider
│   │   └── registry.py              ProviderRegistry + chain config
│   │
│   ├── market_data.py               NEW — fallback orchestrator
│   │
│   ├── mcp/                         NEW
│   │   ├── registry.py              File-driven MCP registry
│   │   ├── in_process.py            Direct module dispatch
│   │   ├── stdio.py                 Subprocess + JSON-RPC framing
│   │   ├── client.py                Common MCPClient interface
│   │   └── builtins/
│   │       ├── yfinance.py          Wraps providers/yfinance
│   │       ├── sec_edgar.py
│   │       └── tavily.py
│   │
│   ├── files/                       NEW
│   │   ├── agents.py                Agent .md loader + frontmatter validator
│   │   ├── instructions.py          Custom instruction .md loader
│   │   ├── mcp_servers.py           MCP server .json loader
│   │   └── skills.py                Skill SKILL.md loader (replaces lib/agent/skills.py logic)
│   │
│   ├── agent/
│   │   ├── harness.py               MODIFIED — reads composition cols, calls persona_layer + user_layer + session_layer; agent-less path skips persona_layer
│   │   ├── prompts.py               MODIFIED — add persona_layer (agent_body, skill_catalog) + user_layer; session_layer gains custom_instruction_bodies
│   │   ├── builtin_tools.py         MODIFIED — `skill(slug)` tool loads SKILL.md and returns body as tool result (SkillTool model)
│   │   └── [other agent modules unchanged]
│   │
│   ├── fmp_mcp.py                   DELETE
│   └── openbb.py                    DELETE
│
└── data/                            NEW (or expanded)
    ├── starter_agents/              5 .md starters
    ├── starter_skills/              5 skill dirs
    ├── starter_custom-instructions/ 3-4 .md starters
    └── starter_mcp-servers/         3 .json starters (yfinance, sec_edgar, tavily)

frontend/src/
├── pages/
│   ├── Workspace.jsx                NEW — shell at /
│   └── [existing pages render inside shell]
│
├── components/
│   ├── workspace/
│   │   ├── Sidebar.jsx              NEW — Pinned/Recents/Dashboards/Folders
│   │   ├── ChatComposer.jsx         NEW — chip row + input
│   │   ├── ConfigureToolsModal.jsx  NEW — skills/MCPs/instructions multi-select
│   │   ├── ThreadView.jsx           NEW — embeds existing CanvasStream
│   │   ├── FileEditor.jsx           NEW — Monaco wrapper
│   │   └── ThreadMemoryDrawer.jsx   NEW — header-button drawer
│   ├── settings/
│   │   └── [sub-pages: ApiKeys, Permissions, Privacy, Defaults, Appearance, About]
│   └── [existing components mostly unchanged]
│
├── stores/
│   ├── compositionStore.js          NEW — agent_slug, skill_slugs, mcp_slugs, instruction_slugs, model
│   ├── filesStore.js                NEW — file tree per kind, dirty state
│   ├── chatStore.js                 MODIFIED — composition flows in
│   └── [existing stores unchanged]
│
└── hooks/
    └── useFileEditor.js             NEW — Monaco lifecycle, save guards

~/.nirvana/
├── agents/
│   ├── general-analyst.md           Seeded on first boot from data/starter_agents/
│   ├── macro-strategist.md
│   ├── contrarian-bear.md
│   ├── deep-research.md
│   └── quick-look.md
├── skills/
│   ├── research-stock/SKILL.md
│   ├── yield-curve-read/SKILL.md
│   ├── earnings-recap/SKILL.md
│   ├── bear-case/SKILL.md
│   └── quick-quote/SKILL.md
├── custom-instructions/
│   ├── show-citations.md
│   ├── terse-mode.md
│   └── cite-sec.md
├── mcp-servers/
│   ├── yfinance.json
│   ├── sec-edgar.json
│   └── tavily.json
├── config.json                      EXTENDED — provider_chain, permissions, api keys
├── nirvana.db                       Migration: 4 nullable cols on conversations
└── market_data.duckdb               Cache (re-keyed)
```

---

## Phases

**Priority sequence (2026-05-17 revision):** Phase 1 → Phase 2 → **Phase 4** → Phase 5 / Phase 6 (parallel) → Phase 3 (MCP) → Phase 7. Phase 3 is deferred but not deleted — the implementation surface is still authoritative when it returns.

### Phase 1 — Provider rewire (yfinance + sec_edgar)  ✅ MERGED (PR #9, commit `239112b`)
- Build `lib/providers/{base,yfinance,sec_edgar,registry}.py` conforming to Protocols.
- Build `lib/market_data.py` orchestrator (1-deep chains; structured per-attempt logging; envelope wrapping happens here, single point).
- Rewire consumers (`routes/securities.py`, `routes/portfolio.py`, `routes/etf.py`, `lib/scheduler.py`, `lib/agent/tools.py`, `lib/agent/builtin_tools.py`) one at a time, smoke each.
- Delete the four lossy routes per the feature-drop table (analyst, valuation, market/movers, market/calendar) and their frontend components (`AnalystCoverage`, `ValuationChart`, `EstimatesBadge`, `CalendarWidget`); strip references from `StockRow.jsx` and `Discover.jsx`.
- Delete `lib/openbb.py`, `lib/fmp_mcp.py`, `app/main.py::configure_openbb()` and its startup-hook call. Unmount `routes/market.py` and delete the file.
- Drop OpenBB SDK from `requirements.txt`. Confirm `yfinance` (already present) and add `sec-edgar` / direct EDGAR client per implementation choice.
- Strip "FMP plan constraints" section from `CLAUDE.md`.
- DuckDB cache rows re-key to include `source='yfinance'`. Existing rows: drop on first boot of the new code (cache, not state — safe).

### Phase 2 — File-based config layer  ✅ MERGED (PR #10, commit `93667d8`)
- `lib/files/{agents,instructions,mcp_servers,skills}.py` loaders + frontmatter validation.
- Routes `/api/files/<kind>/<slug>` (GET/PUT/POST/DELETE), path-validated.
- Backend file watcher → cache invalidation hooks. *(Cache-invalidator registry shipped; an actual filesystem watcher is deferred — current invalidation fires on HTTP writes only. FS edits from $EDITOR currently rely on the per-call `dir_fingerprint` re-read, which is fine for a single-user desktop app.)*
- Alembic migration: 5 nullable cols on `conversations` (`agent_slug`, `skill_slugs`, `mcp_server_slugs`, `custom_instruction_slugs`, `model`).
- `ensure_sqlite_columns(engine)` patcher in `database.py` so existing desktop installs gain new nullable columns on next boot without dropping the DB.
- First-boot seeder: copy `backend/data/starter_<kind>/*` → `~/.nirvana/<kind>/` if missing.
- One-shot: export legacy DB `Skill` rows to filesystem; mark complete in `~/.nirvana/config.json` (`migrations_complete: [...]`); drop table in follow-up release.

### Phase 3 — MCP subsystem  ⏸ DEFERRED (2026-05-17)

Skipped in favor of getting Skills / Agents / Custom Instructions to the user first. Re-enters the queue between Phase 6 and Phase 7. While deferred:

- `mcp_server_slugs` on conversations is persisted but ignored at turn time — the agent only sees the existing internal tool registry.
- The "Configure tools" modal in Phase 5 shows the MCP section in a disabled/empty state with a "Coming soon" affordance, or omits it.
- Starter `~/.nirvana/mcp-servers/*.json` files still ship (they're harmless data), and the file editor in Phase 6 can still open them — there's just nothing dispatching them yet.
- `tavily` built-in stays disabled by default; no Tavily key UX needed until Phase 3 returns.

Implementation surface when it lands (unchanged from original Phase 3):
- `lib/mcp/registry.py` — load MCP files, dispatch by `transport`.
- `lib/mcp/in_process.py` — direct module dispatch.
- `lib/mcp/stdio.py` — subprocess + JSON-RPC framing; per-`(slug, conv_id)` lifecycle; 5-min idle kill.
- `lib/mcp/builtins/{yfinance,sec_edgar,tavily}.py` — wrap providers + tavily client.
- `/api/mcp-servers/<slug>/test` test-connection endpoint.

### Phase 4 — Harness wires up live composition  ✅ MERGED (PR #11, commit `6837454`)

The user-facing payoff for Phase 2: bind a conversation's `agent_slug` / `skill_slugs` / `custom_instruction_slugs` to the actual prompt the model sees. MCP wiring is deferred with Phase 3; the harness reads `mcp_server_slugs` but treats it as a no-op until then.

- `harness.py` reads composition cols from conversation row each turn.
- Loads agent file → `persona_layer.system_prompt`. Skill catalog (slug + description, live from disk) injected into `persona_layer`.
- Custom-instruction bodies loaded per turn → injected into `session_layer`.
- ~~MCP selection drives tool registry (catalog refresh on cache miss).~~ **Deferred with Phase 3.** Tool registry continues to be the existing internal tools registered in `app/lib/agent/builtin_tools.py` (watchlist / quote / history / memory / pending-action) plus the new `skill(slug)` tool below. `mcp_server_slugs` is read but doesn't drive the catalog yet.
- Five-tier prompt: `system → persona → user → session → turn`. Cache breakpoints at end of `system`, `persona`, `user`.
- **Agent-less path:** if `agent_slug` is null, skip `persona_layer`; assemble `system → user → session → turn` only. No skill catalog, no MCP catalog. Internal tools remain available.
- Silent fallback to `DEFAULT_MODEL` if conversation/agent model is missing/keyless.
- `builtin_tools.py` adds `skill(slug)` tool: loads `~/.nirvana/skills/<slug>/SKILL.md`, returns the markdown body as the tool result. No execution sandbox; the agent uses existing tools per the SKILL.md instructions.

### Phase 5 — Workspace UI shell  ✅ COMPLETE on `feature/agent-workspace-shell` (pending PR)
- `Workspace.jsx` mounted at `/` (and `/workspace`). ✅ landed in commit `4fd948e`.
- Composition chip row inline (agent, model, "Configure tools"). ✅ landed in commit `4fd948e`; Tools chip wired to modal in commit `acafadb`.
- Sidebar: New chat, Search, Pinned, Recents, Dashboards group, four file folders, user info popover. ✅ landed 2026-05-21 (commit `acafadb`); right-click pin gesture for threads + files landed 2026-05-22 (commit `d57d771`).
- Polymorphic center pane: chat composer (default) | chat stream | file editor | dashboard route. *(File-editor route is Phase 6; the other three render through the existing `<Outlet />`.)*
- "Configure tools" modal for skills + instructions multi-select. **MCP section disabled or hidden while Phase 3 is deferred** — re-enable when MCP lands. ✅ landed in commit `acafadb` (MCP section visible but every row disabled with a "Coming soon" tag).
- No persistent right rail; thread memory drawer behind chat-header button. ✅ landed 2026-05-22 — `ThreadMemoryDrawer` opens from the existing TopBar "Memory" button (which replaced the dead right-rail toggle); backed by new `routes/memory.py` (GET conversation memory, DELETE single fact, clear session-memory) with ownership checks and pytest coverage.
- Existing dashboard routes render inside the new shell. ✅ (App.jsx routes nested under Workspace.)

### Phase 6 — File editor  ✅ COMPLETE on `feature/agent-workspace-shell` (commit `b45b1eb`)
- Monaco lazy-loaded on first file click. ✅
- Format-aware: `.md` (frontmatter highlight + split preview), `.json` (form + raw toggle), `.py` (syntax). ✅
- Explicit Cmd+S save, dirty indicator, navigation guards. ✅
- Save → backend cache invalidation hooks. ✅ (invalidators wired in `lib/files/base.py`; full FS watcher deferred — see Phase 2 closeout note above)
- Sidebar context menu: New / Rename / Duplicate / Delete. ✅

### Phase 7 — Starters + attachment + Settings + polish  ✅ COMPLETE on `feature/agent-workspace-shell` (commits `d96a25c`, `5094fb4`, `ad6a51e`)
- 5 starter agent `.md` files: General Analyst, Macro Strategist, Contrarian Bear, Deep Research, Quick Look. ✅
- 5 starter skills: `research-stock`, `yield-curve-read`, `earnings-recap`, `bear-case`, `quick-quote`. ✅
- 4 starter custom instructions: `show-citations`, `terse-mode`, `cite-sec`, `inr-ist` (INR/IST formatter). ✅
- 3 built-in MCP server files: `yfinance` + `sec-edgar` (enabled), `tavily` (disabled — waits on Phase 3). ✅
- "Send to AI" buttons on dashboards push artifact JSON into the new thread's first user message. ✅ — `SendToAIButton` calls `clearMessages()` then sends with the captured snapshot; the optimistic user message carries `metadata.component_context`; `AttachmentChip` renders the payload as an expandable pill.
- Settings page sub-routes: API Keys / Permissions / Privacy / Model Defaults / Appearance / About. ✅ — All six sub-pages backed by `/api/settings`, `/api/settings/permissions`, `/api/settings/reset-starters`, `/api/auth/me`, and `/api/memory/facts`. New `themeStore` powers the Appearance page.

**Parallelism (2026-05-17 revision):** Phases 1 → 2 → **4** sequential. Phase 5 and Phase 6 overlap once Phase 4 lands. Phase 3 (MCP) inserts after 5/6 and before Phase 7. Phase 7 is final polish.

---

## Verification Plan

**Backend (`pytest backend/tests/` green):**
- `test_providers_yfinance.py` — Quote/History/Fundamentals/News protocol conformance.
- `test_providers_sec_edgar.py` — Filings (Form 4 insider trades, 10-K, 10-Q).
- `test_market_data_orchestrator.py` — fallback triggers (error, timeout, empty).
- ~~`test_mcp_in_process.py`~~ — *Deferred with Phase 3.*
- ~~`test_mcp_stdio.py`~~ — *Deferred with Phase 3.*
- `test_files_loaders.py` — frontmatter validation per kind; rejected on malformed YAML.
- `test_first_boot_seed.py` — copy-if-missing idempotency; user edits preserved.
- `test_persona_user_layers.py` — cache breakpoints land at end of system/persona/user; framework system_layer never replaced by agent body; agent-less path skips persona_layer entirely.
- `test_session_layer.py` — session_memory and custom_instruction_bodies live in session_layer; clearing memory resets only the JSON column; toggling a CI on a thread changes session prefix without touching persona.
- `test_skill_tool.py` — `skill(slug)` loads SKILL.md and returns the markdown body verbatim as the tool result; missing slug returns a structured error; catalog reflects the on-disk filesystem.
- `test_live_composition.py` — editing agent file changes next turn's prompt; switching agent on existing thread works; missing slug graceful; mid-stream chip edit does not affect the in-flight turn.
- `test_agentless_path.py` — conversation with `agent_slug=null` builds `system → user → session → turn` only; internal tools available; no skill_catalog injected.

**Frontend (`cd frontend && npx vitest run` green):**
- `compositionStore.test.js` — chip state, agent-suggests-defaults flow.
- `filesStore.test.js` — dirty tracking, save flow.
- Monaco lazy-load smoke.

**End-to-end (`cd frontend && npx tauri dev`):**
- First run: `~/.nirvana/{agents,skills,custom-instructions,mcp-servers}/` populate with starters; sidebar renders 5 agents, 5 skills, 3 MCPs, 3 instructions.
- Create new thread with Macro Strategist; chip row pre-filled with defaults; modal shows checked skills/MCPs.
- Edit `~/.nirvana/agents/macro-strategist.md` body; send another turn — new prompt visible in agent's response style.
- Switch chip to Contrarian Bear mid-thread; next turn uses Bear; past turns unchanged.
- Delete a skill file; reopen a thread that referenced it; thread loads, the skill is silently absent from the catalog.
- ~~Add a stdio MCP (e.g., `uvx mcp-server-git`) via "+ New MCP server" → file editor → form view → save → test-connection → toggle into agent → next turn calls a git tool.~~ *Deferred with Phase 3.*
- "Send to AI" on a watchlist; agent picker; new thread opens with watchlist payload prepended.
- Force yfinance failure (mock 429 / network error); watchlist page shows graceful error envelope; agent gets the same envelope and responds with the staleness note.

---

## Out of Scope (explicit deferrals)

- Dashboards as agent-rendered artifacts (v2/v3)
- Per-agent permission overrides (v2)
- Skill marketplace / share / export (v3)
- Multi-user / cloud (v3)
- Real-time pricing via broker APIs — IBKR + Zerodha Kite (separate effort)
- HTTP/SSE MCP transport (v2)
- Tool-level (not server-level) MCP allowlist (v2)
- Frontmatter-id-based slug stability (v2 if collab demands it)
- Snapshot freeze model (rejected; live composition wins)

---

## Success Criteria

1. A user with zero config can start the app, click "General Analyst" in the sidebar, send a message, and get useful research streamed back via yfinance + sec_edgar.
2. A power user can create a new agent in the file editor with a long system prompt, attach 2 skills + 1 custom instruction + 2 MCPs via the modal, and start chatting in under 60 seconds.
3. Editing a starter agent file (e.g., adjusting Macro Strategist's prompt) immediately affects the next turn of every thread using that agent — no restart.
4. Switching the agent chip on an existing thread mid-conversation works; the next turn uses the new agent's prompt; the transcript stays intact.
5. If yfinance returns empty/errors for a symbol, the watchlist page renders the staleness envelope; the agent receives the same envelope and notes the gap rather than fabricating numbers.
6. Adding a user-provided stdio MCP (e.g., `uvx mcp-server-git`) takes under a minute from "+ New MCP server" → save → test-connection → toggle into an agent. *(Deferred with Phase 3 — covered by Phase 3's own acceptance, not by the priority MVP.)*
7. Deleting a skill or MCP file referenced by an open thread does not break opening or reading that thread; subsequent turns simply lack that tool.
8. With no network: the app launches, prior conversations are readable, and any agent turn that needs network produces a clear "this provider needs network" error envelope rather than hanging.
9. A single structured log channel records every provider fallback (`{provider, op, symbol, reason, latency_ms}`).

---

## Existing Code to Reuse

| Need | Reuse |
|---|---|
| Tool protocol, registry, executor | `app/lib/agent/{tool_protocol,tool_registry,tool_executor,tool_adapter}.py` — no changes |
| Permissions | `app/lib/agent/permissions.py` — no changes (per-user config flows through unchanged) |
| Circuit breaker, iteration cap | `app/lib/agent/breaker_box.py` — no changes |
| Layered prompt assembly | `app/lib/agent/prompts.py` — extended with `persona_layer` + `user_layer` |
| Session memory | `app/lib/agent/session_memory.py` + `Conversation.session_memory` — no changes |
| Tiered context compaction | `app/lib/agent/compaction.py` — no changes |
| State patches | `app/lib/agent/{state_log,state_patch}.py` — no changes |
| Pending-action / write confirmation | `app/models/pending_action.py` + `services/action_executor.py` — no changes |
| Streaming SSE | `app/routes/chat.py` — extend payload (composition cols), not replace |
| Existing skills.py + system_skills/ | Replaced by `lib/files/skills.py` reading filesystem |
| Drag-to-reorder | `@dnd-kit/sortable` (already in `frontend/package.json`) — used in providers chain editor |
| Monaco editor | `@monaco-editor/react` (new dep) |
| aiContextStore | `frontend/src/stores/aiContextStore.js` — reuse for "Send to AI" attachment context |
| useAISerializable | `frontend/src/hooks/useAISerializable.js` — reuse on dashboard pages |

---

## Open Items to Resolve During Build

1. **Tavily API key** — required for `tavily` built-in MCP. Add `TAVILY_API_KEY` to Settings → API Keys; built-in MCP shows `enabled: false` if key absent. *(Deferred with Phase 3.)*
2. **Frontmatter schema enforcement** — strict validation on save (reject malformed YAML), or accept and surface warnings? **Decided: strict** — see `app/lib/files/base.py::parse_frontmatter` (raises `FrontmatterError` on malformed YAML or missing delimiters). Shipped in Phase 2.
3. **Search behavior** — Cmd+K palette across threads + files? Or sidebar search input filters within current section? Recommend a single Cmd+K palette.
4. **Pinned semantics for files vs threads** — both via right-click "Pin"; unified Pinned section. Confirmed.
5. **Existing routes (`/agent`, `/agent-hub`)** — redirect to `/`. Confirmed.


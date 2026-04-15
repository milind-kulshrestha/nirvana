# Nirvana AI Platform Evolution

> Turn Nirvana from a watchlist app with AI chat into a **user-programmable AI financial platform** where the agent can extend its own UI.

**Date:** 2026-03-31
**Status:** Draft

---

## Vision

Users maintain a **workspace** of skills, agents, custom instructions, and memory — all visible and editable from the UI in a folder-like structure (inspired by Claude Code's `.claude/` directory). The agent uses these alongside financial tools for complex analysis. Critically, the agent also has **access to Nirvana's own source code**, so it can add new dashboard tabs, components, or metrics when users request them.

---

## Architecture Overview

### The Workspace (`~/.nirvana/workspace/`)

A file-based workspace that the agent reads at runtime and the UI renders as a tree. This is the single source of truth for user customizations — no more split between SQLite `skills` table and filesystem.

```
~/.nirvana/workspace/
├── INSTRUCTIONS.md              # Global custom instructions (like CLAUDE.md)
├── memory/
│   ├── MEMORY.md                # Index (loaded into every conversation)
│   ├── user_profile.md          # Typed memory: user
│   ├── feedback_terse.md        # Typed memory: feedback
│   └── market_thesis_nvda.md    # Typed memory: market_context
├── skills/
│   ├── earnings-analysis/
│   │   └── SKILL.md             # Skill definition with frontmatter
│   ├── sector-rotation/
│   │   └── SKILL.md
│   └── portfolio-rebalance/
│       └── SKILL.md
├── agents/
│   ├── research/
│   │   └── AGENT.md             # Agent definition: tools, model, instructions
│   ├── technical-analyst/
│   │   └── AGENT.md
│   └── code-builder/
│       └── AGENT.md             # Special agent with source code access
└── tools/
    └── custom/                  # Future: user-defined MCP tool configs
```

**Key design decisions:**
- **Files, not DB rows.** Skills/agents/instructions are markdown files on disk, same as Claude Code. The UI reads/writes them via API. The agent reads them directly. No sync issues.
- **Frontmatter + content pattern.** Every `.md` file uses YAML frontmatter for metadata (name, description, type, model, allowed_tools) and markdown body for the actual content.
- **Migration:** Existing DB skills (`Skill` model) get exported to `~/.nirvana/workspace/skills/` on first run. The `skills` table becomes a read-through cache / is deprecated.

### File Formats

#### INSTRUCTIONS.md (Global Custom Instructions)
```markdown
# Custom Instructions

Always use metric units. Prefer fundamental analysis over technical.
When analyzing a stock, always check insider trading activity.
Never recommend penny stocks or crypto.
```
Loaded into every conversation's system prompt, similar to Claude Code's `CLAUDE.md`.

#### SKILL.md
```markdown
---
name: earnings-analysis
description: Deep-dive earnings analysis with peer comparison
when_to_use: When user asks to analyze earnings, quarterly results, or EPS
allowed_tools: [get_quote, get_fundamentals, get_earnings, query_market_data]
model: null  # inherit from conversation
---

## Instructions

1. Fetch the latest earnings data for the target symbol
2. Compare EPS actual vs estimates for last 4 quarters
3. Pull revenue growth trend (YoY)
4. Compare margins to sector peers
5. Check for earnings revisions in analyst estimates
6. Summarize with a bull/bear case

## Output Format
Use a structured table for the quarterly comparison...
```

#### AGENT.md
```markdown
---
name: research
description: General-purpose financial research agent
model: anthropic/claude-sonnet-4-6
allowed_tools: [get_quote, get_fundamentals, search_symbol, query_market_data, export_report]
disallowed_tools: [propose_action]  # research agents can't trade
max_turns: 20
---

## System Instructions

You are a financial research analyst. Focus on data-driven analysis.
Always cite your data sources and include relevant numbers.
When uncertain, say so rather than speculate.
```

#### code-builder AGENT.md (Self-Modifying Agent)
```markdown
---
name: code-builder
description: Adds new features to Nirvana's dashboard and UI
model: anthropic/claude-sonnet-4-6
allowed_tools: [read_file, write_file, edit_file, list_dir, grep_search, bash]
requires_confirmation: true  # Always confirm before writing code
source_access:
  - frontend/src/
  - backend/app/
---

## System Instructions

You are a developer agent that can modify Nirvana's source code to add new features.
The user may ask you to:
- Add a new dashboard tab or metric card
- Create a new chart component
- Add a new API endpoint for data
- Modify existing UI components

### Project Structure
- Frontend: React + Vite + TailwindCSS + shadcn/ui at `frontend/src/`
- Backend: FastAPI + SQLAlchemy at `backend/app/`
- Components: `frontend/src/components/`
- Pages: `frontend/src/pages/`
- Routes: `backend/app/routes/`

### Rules
1. Always use existing shadcn/ui components and Tailwind classes
2. Follow the existing code style (check nearby files)
3. Never modify auth, database, or security code
4. After making changes, explain what was changed and how to verify
5. Propose changes first, then implement after confirmation
```

---

## Implementation Phases

### Phase 1: Workspace Backend (Foundation)
**Goal:** File-based workspace with CRUD API

**Backend:**
- `app/lib/workspace.py` — Workspace manager class
  - `list_tree()` → recursive directory listing
  - `read_file(path)` → read with frontmatter parsing
  - `write_file(path, content)` → write with validation
  - `delete_file(path)` → delete with confirmation
  - `move_file(src, dst)` → rename/move
  - Path traversal protection (must stay within `~/.nirvana/workspace/`)
- `app/routes/workspace.py` — REST API
  - `GET /api/workspace/tree` → full tree structure
  - `GET /api/workspace/file?path=skills/foo/SKILL.md` → file content
  - `PUT /api/workspace/file?path=...` → create/update
  - `DELETE /api/workspace/file?path=...` → delete
  - `POST /api/workspace/move` → rename/move
- Migration script: export existing `Skill` DB rows → workspace files
- `app/lib/workspace_loader.py` — Load workspace items into agent context
  - `load_instructions()` → read INSTRUCTIONS.md
  - `load_skills()` → scan skills/ dir, parse frontmatter
  - `load_agents()` → scan agents/ dir, parse frontmatter
  - `load_memory()` → read MEMORY.md index + relevant topic files

**Changes to existing code:**
- `harness.py` → `build_system_prompt()` injects INSTRUCTIONS.md + MEMORY.md
- `skills.py` → reads from workspace dir instead of DB + system_skills dir
- `prompts.py` → includes workspace context sections

### Phase 2: Workspace UI (File Browser)
**Goal:** Browse, create, edit workspace items from the UI

**New sidebar section:** "Workspace" in LeftSidebar (between Research and Market)
**New page:** `/workspace` with tree view + editor

**Components:**
- `WorkspaceTree.jsx` — Collapsible folder tree (lucide icons per type)
  - 📁 skills/ → ⚡ skill items
  - 📁 agents/ → 🤖 agent items
  - 📁 memory/ → 🧠 memory items
  - 📄 INSTRUCTIONS.md → 📋 instructions
- `WorkspaceEditor.jsx` — Monaco-style markdown editor
  - Frontmatter form (name, description, type fields) above raw editor
  - Preview pane for rendered markdown
  - Save/revert buttons
- `CreateItemDialog.jsx` — Templates for new skills/agents/instructions
  - Pre-filled templates with commented examples
- `WorkspaceStore.js` — Zustand store for workspace state

**Layout:** Split pane — tree on left (250px), editor on right

### Phase 3: Agent Integration
**Goal:** Agent uses workspace items at runtime

**Skills:**
- Agent's tool list includes all active skills from workspace
- `skill` tool loads SKILL.md content and follows it
- Skill `allowed_tools` restricts which tools the skill can use
- `when_to_use` field enables auto-invocation (agent picks the right skill)

**Custom Instructions:**
- INSTRUCTIONS.md content injected into system prompt after base prompt
- Supports `{{date}}`, `{{portfolio_value}}` template variables

**Memory (adapted from Claude Code):**
- Four types: `user`, `feedback`, `market_context`, `reference`
- MEMORY.md index always in context (capped at 200 lines like Claude Code)
- Topic files loaded on-demand when relevant
- Auto-extraction after each conversation turn (background, like Claude Code's extractMemories)
- "Before recommending from memory" verification step

**Agent Definitions:**
- Users can define custom agents with specific tool sets and instructions
- Chat UI lets user pick which agent to use (dropdown or `/agent research`)
- Agent definitions set model, allowed_tools, max_turns, system instructions

### Phase 4: Code Builder Agent (Self-Modifying)
**Goal:** Agent can modify Nirvana's source code to add features

**New tools for the code-builder agent:**
- `read_file` — Read any file within allowed source paths
- `write_file` — Write/create files (with confirmation)
- `edit_file` — Partial file edit (string replacement, like Claude Code's FileEditTool)
- `list_dir` — List directory contents
- `grep_search` — Search code with ripgrep
- `bash` — Run shell commands (read-only by default, write with confirmation)

**Permission model:**
- Code-builder agent requires explicit confirmation for all write operations
- The UI shows a diff preview before applying changes
- Source access restricted to `frontend/src/` and `backend/app/` (configurable in AGENT.md)
- Never modifies: auth, database schema, security, config files

**Workflow:**
1. User: "Add a tab that shows my portfolio's sector allocation as a pie chart"
2. Agent reads existing code structure (pages, components, routes)
3. Agent proposes a plan: new component `SectorAllocation.jsx`, new route, data endpoint
4. User confirms
5. Agent writes the files, explains what changed
6. Hot-reload picks up changes in dev mode (Vite HMR)
7. In production: changes staged for next build

**Source context injection:**
- On startup, build a condensed map of the source tree (file list + key exports)
- Inject as system context so the agent knows what exists without reading everything
- The CLAUDE.md / project README is included for architectural context

### Phase 5: Advanced Features
**Goal:** Polish and power-user features

- **Conversation cost tracking** — Per-session token/cost display (from Claude Code's cost-tracker)
- **Context compaction** — Structured summarization when context grows (from Claude Code's compact system)
- **Sub-agent spawning** — Main agent can fork research sub-agents (from Claude Code's AgentTool)
- **Skill marketplace** — Export/import skills as `.nirvana-skill` packages
- **Workspace sync** — Optional git-backed workspace for version control
- **Workspace templates** — Pre-built workspace setups (value investor, day trader, etc.)

---

## Data Flow

```
User → Chat UI → /api/chat/send
                      ↓
              ChatService.stream_chat()
                      ↓
              InvestmentAgent.__init__()
                ├── workspace_loader.load_instructions()  → system prompt
                ├── workspace_loader.load_memory()        → system prompt
                ├── workspace_loader.load_skills()        → tool list + metadata
                └── workspace_loader.load_agents()        → agent config
                      ↓
              Agent loop (tool calls)
                ├── Financial tools (get_quote, etc.)
                ├── Skill tool (loads SKILL.md, follows instructions)
                ├── Memory tools (read/write memory files)
                └── Code tools (read_file, write_file, edit_file)  [code-builder only]
                      ↓
              Response streamed to UI
                      ↓
              Background: extract_memories() → workspace/memory/
```

---

## UI Mockup (Workspace Page)

```
┌──────────────────────────────────────────────────────────┐
│  Nirvana                     Workspace                   │
├────────┬─────────────────────────────────────────────────┤
│ 📋 Inst │  skills / earnings-analysis / SKILL.md         │
│ ──────  │  ┌─────────────────────────────────────────┐   │
│ ⚡ Skills│  │ name: earnings-analysis                 │   │
│  ├ earn │  │ description: Deep-dive earnings...      │   │
│  ├ sect │  │ when_to_use: When user asks to ana...   │   │
│  └ port │  │ allowed_tools: get_quote, get_fund...   │   │
│ 🤖 Agents│  ├─────────────────────────────────────────┤   │
│  ├ rese │  │ ## Instructions                         │   │
│  ├ tech │  │                                         │   │
│  └ code │  │ 1. Fetch the latest earnings data...    │   │
│ 🧠 Memory│  │ 2. Compare EPS actual vs estimates...   │   │
│  ├ MEMO │  │ 3. Pull revenue growth trend (YoY)      │   │
│  ├ user │  │ ...                                     │   │
│  └ nvda │  │                                         │   │
│         │  └─────────────────────────────────────────┘   │
│ [+ New] │  [Save] [Revert] [Delete]                      │
└────────┴─────────────────────────────────────────────────┘
```

---

## Effort Estimates

| Phase | Description | Effort | Dependencies |
|-------|-------------|--------|-------------|
| **1** | Workspace backend + API | 2-3 days | None |
| **2** | Workspace UI (tree + editor) | 3-4 days | Phase 1 |
| **3** | Agent integration | 2-3 days | Phase 1 |
| **4** | Code builder agent | 3-4 days | Phase 3 |
| **5** | Advanced features | 3-5 days | Phase 3 |

**Total: ~13-19 days** (Phases 1-3 are MVP: ~7-10 days)

---

## Key Patterns Borrowed from Claude Code

| Claude Code Pattern | Nirvana Adaptation |
|---|---|
| `.claude/skills/` directory | `~/.nirvana/workspace/skills/` |
| `CLAUDE.md` custom instructions | `INSTRUCTIONS.md` in workspace root |
| `memdir/` with MEMORY.md index | `workspace/memory/` with typed memories |
| `extractMemories` background agent | Auto-extract after each turn |
| `BundledSkillDefinition` with frontmatter | `SKILL.md` with YAML frontmatter |
| `AgentTool` with tool allowlists | `AGENT.md` with `allowed_tools` |
| `cost-tracker.ts` per-model tracking | Session cost display in UI |
| `compact/` conversation compression | Structured compaction with summary template |
| `FileEditTool` / `FileWriteTool` | Code-builder agent tools |
| `coordinatorMode` for multi-agent | Agent picker in chat UI |
| `loadSkillsDir` with frontmatter parsing | `workspace_loader.py` scanning |
| Permission system (`canUseTool`) | Tiered permissions per agent type |

---

## Open Questions

1. **Hot reload in production?** Dev mode has Vite HMR, but production Tauri builds are static. Options: (a) always dev-mode-like with file watching, (b) rebuild on code changes, (c) dynamic component loading
2. **Workspace git sync?** Should the workspace be a git repo for version control? Adds complexity but enables rollback
3. **Multi-file skills?** Claude Code allows skills to have `files: Record<string, string>` for reference data. Worth supporting? (Probably yes for complex analysis skills that need lookup tables)
4. **Agent isolation?** Should sub-agents run in separate processes or just separate context windows? Separate processes are safer for code-builder

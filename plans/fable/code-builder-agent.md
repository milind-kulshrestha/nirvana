# Code-Builder Agent

## What It Is

A special agent (a `.md` file at `~/.nirvana/agents/code-builder.md`) that has **file-system tools scoped to Nirvana's source code**. When a user says "add a news feed tab" or "make the portfolio chart show sector allocation," the agent reads the codebase, plans the edit, proposes a diff, and — after user approval — writes the changes. It's a self-modifying application.

---

## Architecture

### 1. Agent Definition

A standard agent file like any other. The difference is what tools it gets:

```markdown
---
name: Code Builder
description: Modifies Nirvana's own source code to add features, fix bugs, or customize the UI.
icon: wrench
model: anthropic/claude-sonnet-4-6
default_skills: [nirvana-codebase-map]
default_custom_instructions: [code-style]
---
You are the Nirvana Code Builder. You have access to read and edit the application's
source code. You work carefully: read first, plan, propose changes for confirmation,
then apply.

## Scoped Access
- Frontend: frontend/src/ (React + shadcn + Tailwind)
- Backend: backend/app/ (FastAPI + SQLAlchemy)
- You CANNOT access: .env, config.json, secrets, node_modules, .git

## Workflow
1. Understand the request
2. Read relevant files to understand current structure
3. Plan changes (explain to user)
4. Propose edits via propose_code_change (user must approve)
5. Apply approved edits
6. Suggest how to verify (hot-reload or restart)
```

### 2. New Tools (5 total)

These plug into the existing `ToolRegistry` and `ToolProtocol` exactly like every other tool:

| Tool | Classification | Description |
|------|---------------|-------------|
| `read_source_file` | READ | Read a file from the allowed source tree |
| `list_source_dir` | READ | List directory contents (tree view) |
| `search_source` | READ | Grep/ripgrep across the source tree |
| `propose_code_change` | WRITE → **Ask** | Show a unified diff for user approval |
| `apply_code_change` | DESTRUCTIVE → **Ask** | Write approved edits to disk |

The key insight: `propose_code_change` uses the existing **permission pipeline** (`permissions.py`). Since it's classified WRITE, it automatically triggers the `Ask` flow → creates a `PendingAction` → the frontend shows the confirmation UI → user approves/rejects. No new frontend work needed for the approval flow.

### 3. Sandboxing (Defense-in-Depth)

```python
# Allowed paths — everything else is denied
ALLOWED_ROOTS = [
    Path("frontend/src"),
    Path("backend/app"),
]

# Explicit denials — even within allowed roots
DENIED_PATTERNS = [
    "**/.env*",
    "**/config.json",
    "**/secret*",
    "**/__pycache__/**",
    "**/node_modules/**",
]

# Max file size for writes (prevent accidental large blobs)
MAX_WRITE_SIZE = 50_000  # chars

# Max edits per turn (circuit breaker)
MAX_EDITS_PER_TURN = 5
```

This maps directly to the `BreakerBox` pattern already in `harness.py:346` — just add a `code_edit` breaker alongside the existing `tool` breaker.

### 4. The Diff-Then-Apply Pattern

This is the critical UX decision. The agent **never writes directly**. It always:

1. **Proposes** — generates a structured diff object:

```json
{
  "action_type": "code_change",
  "action_payload": {
    "changes": [
      {
        "file": "frontend/src/pages/NewsFeed.jsx",
        "operation": "create",
        "content": "import { useEffect... }"
      },
      {
        "file": "frontend/src/App.jsx",
        "operation": "edit",
        "old_string": "{ path: '/portfolio'",
        "new_string": "{ path: '/portfolio' },\n    { path: '/news', element: <NewsFeed /> }"
      }
    ],
    "summary": "Creates a NewsFeed page and adds a route in App.jsx"
  }
}
```

2. **User sees a rich diff** in the `PendingActionsBar` component (already exists in `frontend/src/components/chat/PendingActionsBar.jsx`). Extend it to render diffs with syntax highlighting.

3. **On confirm** — the existing `/actions/{action_id}/confirm` route fires, which triggers the actual write via `apply_code_change`.

### 5. How It Fits the Existing Harness

The harness already supports everything needed:

- **Tool registration**: `build_builtin_registry()` registers tools → add 5 more tools conditionally (only when the conversation has `agent_slug == "code-builder"`)
- **Permission gating**: WRITE/DESTRUCTIVE tools already flow through `Ask` → `PendingAction` → confirm/reject. Zero new plumbing.
- **Turn logging**: `TurnLogger` captures every tool call. Full audit trail of what the agent read and wrote.
- **Circuit breakers**: `BreakerBox` already limits tool calls. Add a `code_edits` breaker with `max_total=5`.
- **Scratchpad**: The agent accumulates file contents in the scratchpad across iterations, which feeds into `build_iteration_prompt`. Large files get compacted on overflow.

### 6. Implementation Map

```
backend/app/lib/agent/
├── builtin_tools.py        # Add 5 new handlers
├── tools.py                # Add 5 new TOOL_DEFINITIONS schemas  
├── harness.py              # No changes (!)
├── permissions.py          # No changes (!)
├── tool_protocol.py        # No changes (!)
└── code_sandbox.py         # NEW: path validation, sandboxing logic

backend/app/lib/files/
└── base.py                 # Reuse NIRVANA_ROOT, path validation patterns

~/.nirvana/agents/
└── code-builder.md         # The agent persona file

~/.nirvana/skills/
└── nirvana-codebase-map/   # Skill that feeds the agent a compact map
    └── SKILL.md            #   of routes, components, stores (like CODESIGHT.md)
```

### 7. The Codebase Map Skill

The agent needs orientation. Without it, it wastes 10+ tool calls just finding files. Solution: a skill that's auto-invoked containing a compact map:

```markdown
---
name: Nirvana Codebase Map
description: Structural map of Nirvana's source code for the code builder
---
## Frontend (frontend/src/)
- App.jsx — routes, layout
- pages/ — Portfolio, ETFDashboard, Workspace, Settings, etc.
- components/layout/ — AppShell, ComposeBar, LeftSidebar, TopBar
- components/canvas/ — CanvasStream, CanvasBlock, artifacts
- stores/ — chatStore (31 importers), layoutStore, canvasStore
- config.js — API_BASE, imported by 21 files

## Backend (backend/app/)
- routes/ — auth, chat, etf, files, portfolio, securities, settings, watchlists
- lib/agent/ — harness, tools, prompts, permissions, scratchpad
- lib/files/ — agents, skills, instructions (workspace system)
- models/ — Conversation, Message, PortfolioPosition, Watchlist, etc.

## Patterns
- New page: create in pages/, add route in App.jsx, add nav item in LeftSidebar
- New tool: add handler in builtin_tools.py, schema in tools.py, prose in prompts.py
- New store: create in stores/, import in consuming components
```

### 8. What Makes This Hard (and How to Solve It)

| Challenge | Solution |
|-----------|----------|
| **Context window** — source files are large | Selective reading. The agent reads specific files, not the whole tree. The `search_source` tool lets it find what it needs. Compaction drops old reads. |
| **Multi-file edits** — one feature touches 3+ files | The `propose_code_change` tool accepts an array of changes. All-or-nothing approval. |
| **Breaking changes** — agent writes bad code | Hot-reload + user testing. The agent suggests "check localhost:5173/news to verify." Rollback = git checkout. |
| **Scope creep** — agent tries to edit secrets/config | Path sandbox + deny patterns. Hard-coded in `code_sandbox.py`, not configurable. |
| **Token cost** — large files blow the context | `max_result_tokens=4000` per tool (already in `Tool` dataclass). Files are truncated. Agent can request line ranges. |

### 9. Concrete Example Flow

User says: *"Add a dividends column to the portfolio table"*

1. Agent invokes `skill("nirvana-codebase-map")` — gets orientation
2. Agent calls `search_source(query="PortfolioRow", path="frontend/src")` — finds `PortfolioRow.jsx`
3. Agent calls `read_source_file(path="frontend/src/components/PortfolioRow.jsx")` — reads it
4. Agent calls `read_source_file(path="backend/app/lib/agent/builtin_tools.py", lines="599-670")` — reads `handle_get_portfolio_positions`
5. Agent proposes:
   - Edit `PortfolioRow.jsx` to add a `dividendYield` column
   - Edit `builtin_tools.py` to include `dividend_yield` from the quote envelope
6. User sees a rich diff in the chat → clicks **Approve**
7. Files are written. Vite hot-reloads the frontend.

---

## Effort Estimate

- **`code_sandbox.py`** — path validation, deny patterns: ~100 lines, 1 hour
- **5 tool handlers** — read/list/search/propose/apply: ~300 lines, 3 hours
- **5 tool schemas** — in `tools.py`: ~100 lines, 30 min
- **Agent file + skill** — `code-builder.md` + codebase map skill: 1 hour
- **Diff rendering in frontend** — extend `PendingActionsBar` or `ToolResultArtifact` to show syntax-highlighted diffs: 3-4 hours
- **Tests** — sandbox boundary tests, path traversal prevention: 2 hours

**Total: ~1.5 days.** The harness, permissions, pending-actions, and turn-logging all exist. This is purely additive — no refactoring needed.

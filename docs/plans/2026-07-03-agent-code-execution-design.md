# Agent Code Execution — Two-Layer Design

**Date:** 2026-07-03
**Status:** Designed. Phases 1–2 filed as issues; Phases 3–4 filed when reached.

## Goal

Close the gap between the Proactive Loop (epic #86 — the agent *watches*) and the
long-term vision: a fully autonomous agent with market-data access that can
*compute* — write and run code to create and update research for humans to
review. Today there is zero code-execution surface: the closest primitive is the
read-only DuckDB SQL tool (`query_market_data`,
`backend/app/lib/agent/builtin_tools.py:279`), and the MCP client merge into the
tool registry is explicitly stubbed (`backend/app/lib/agent/harness.py:253`).
Epic #86 defers both by design.

## The framing that drives the architecture

"An agent that can code" decomposes into two different capabilities:

1. **Code execution** — a place to run Python. This is a *tool*, not an agent.
   The existing LiteLLM harness already does the agentic loop (streaming,
   permissions, compaction, canvas); what it lacks is one well-built
   `execute_python` tool. That alone unlocks ad-hoc analytics and, with
   save/schedule, persistent tooling.
2. **A coding-agent loop** — iterative edit/test/fix over a repo. That is what
   opencode / OpenHands are for, and it is only needed for the self-extension
   phase.

**Decision: do not adopt an open-source coding agent as the backbone.** They are
repo-centric and would sit outside the envelope / permission / canvas pipeline.
They re-enter later, *delegated behind a tool boundary*, for repo work only.

## Design decisions (from the brainstorm)

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Scope | Full vision, sequenced | Ad-hoc analytics → persistent tooling → self-extending app. |
| Provider | **Provider-agnostic** | The coding layer must work with any LiteLLM provider. Rules out Claude Agent SDK as the core (Anthropic-first), despite being the most capable embeddable option. |
| Sandbox posture | **Tiered** | Pure compute auto-runs restricted; network/filesystem/state escalates to the existing Ask gate. Guardrail, not a security boundary — same single-user local trust model as Claude Code itself. |
| Architecture | **Two-layer** | Execution tool inside the existing harness now; external coding agent delegated later for self-extension only. |

## Architecture

```
Nirvana harness (LiteLLM, any provider)
├── existing builtin tools
├── execute_python          ← Phase 1 (tiered sandbox subprocess)
├── save_script/run_script  ← Phase 2 (+ APScheduler scheduled runs)
├── MCP client merge        ← Phase 3 (finish the stubbed Phase-3 wiring)
└── run_coding_task         ← Phase 4 (delegates to opencode/OpenHands, repo work only)
```

### Phase 1 — `execute_python` (ad-hoc analytics)

New module `backend/app/lib/agent/code_execution.py`, registered through
`build_builtin_registry()` like every other tool.

- **Runner:** subprocess of `sys.executable` (pandas/numpy already ship with the
  sidecar), `cwd` = per-conversation scratch dir
  `~/.nirvana/scratchpad/exec/conv_{id}/`, stripped env, `resource.setrlimit`
  CPU/memory caps (POSIX), wall-clock timeout, stdout/stderr truncation.
- **Tiering:**
  - *Tier A* (READ → auto-run): pure compute + data-bridge reads. Enforced by an
    AST import scan (no `socket`, `requests`, `httpx`, `urllib`, `subprocess`,
    `ctypes`, …) and workspace-relative paths only.
  - *Tier B* (WRITE → Ask): the agent declares `capabilities:
    ["network"|"filesystem"|...]` in the tool input; the AST scan auto-escalates
    undeclared risky imports. Routes through the existing `resolve_permission()`
    pipeline (`backend/app/lib/agent/permissions.py:63`) unchanged.
- **Data bridge:** a `nirvana_data.py` helper injected into the scratch dir
  exposing `quotes()`, `history()`, etc., backed by the DuckDB cache opened
  read-only (same defense layer as `query_market_data`).
- **Output:** ToolResult carries truncated stdout plus a manifest of artifact
  files (PNG/CSV/MD) written to the scratch dir; artifacts flow into canvas
  blocks and attach to `save_research` docs, with a `render_hint` per type.

### Phase 2 — persistent scripts (the agent grows its own tool surface)

- `save_script` / `list_scripts` / `run_script` tools; scripts live in
  `~/.nirvana/scripts/<slug>/` with a manifest (description, params schema,
  tier, optional schedule).
- Scheduled runs reuse the alerts APScheduler job pattern
  (`backend/app/lib/alerts/evaluation.py:43`). Script output feeds View /
  research freshness stamps and the #86 Briefing surface — a saved momentum
  screen becomes a scheduled analytic whose deltas surface in the Briefing.
  This is the bridge between this epic and #86.

### Phase 3 — finish the MCP client

Complete the stubbed merge in `_assemble_tool_pool()`
(`backend/app/lib/agent/harness.py:253`): connect stdio / in-process clients
from the existing `app/lib/files/mcp_servers.py` definitions, merge their tools
into the registry, and permission-classify MCP tools (writes default to Ask).
Orthogonal to Phases 1–2; unblocks external data/tool servers.

### Phase 4 — `run_coding_task` delegation (self-extending app)

- DESTRUCTIVE-classified tool, dev-mode gated. Delegates repo work to an
  external provider-agnostic coding agent. Shortlist: **opencode** headless
  server vs **OpenHands SDK** (Python + LiteLLM, but its Docker-first sandbox is
  awkward inside a desktop app). Decision deferred to a Phase-4 design note.
- Runs against an isolated git worktree; output is a draft PR, never a direct
  merge — mirrors the existing `/loop` posture.

## Sequencing vs epic #86

This epic is a **sibling** of #86, not a child — #86 explicitly scopes out code
execution and MCP. Phase 2's scheduled scripts converge with #86's
scheduled-refresh/Briefing children; build order between the two epics is the
user's call.

## Non-goals

- No security boundary claims: the tiering is misuse resistance for a
  single-user local app, not multi-tenant isolation.
- No provider-specific coding SDK in the core path.
- No Docker requirement in desktop mode.

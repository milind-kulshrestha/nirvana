# Phase 4 — Delegated Self-Extension (`run_coding_task`) — Design Note

**Epic:** #89 (The Agent That Codes) · **Status:** design · **Date:** 2026-07-03

This note resolves the one decision the epic deferred: *which external coding
agent* the harness delegates repo-level work to, and *how* that delegation is
bounded. It is the gate that must clear before any Phase 4 code lands.

## 1. Goal & non-goals

**Goal.** Give the agent a single tool — `run_coding_task(task: str)` — that
delegates a repo-scoped engineering task (write code, run tests) to an external
coding agent running in an **isolated git worktree**, and returns a **draft PR**
for a human to review. This is how the agent extends *its own* codebase without
a human hand-authoring every change.

**Non-goals (unchanged from the epic):**
- No provider-specific coding SDK (e.g. Claude Agent SDK) in the core path — the
  backend stays provider-agnostic behind a seam.
- No auto-merge, ever. Output is a draft PR; humans merge.
- Not enabled by default. Dev-mode gated, off in normal use.
- Not multi-tenant; single-user local trust model (consistent with #90's tiering
  rationale — this is misuse resistance, not a security boundary).

## 2. The decision: reuse our own harness, or adopt an external agent?

> **Owner redirect (2026-07-03):** *"Why don't we use the agentic harness we
> have in Nirvana?"* — adopted as the leading direction. The rest of §2 records
> the external-agent comparison for completeness, but **Option C below
> supersedes it** as the recommended backend.

### Option C — Nirvana's own harness (recommended)

The epic's founding thesis (design doc `2026-07-03-agent-code-execution-design.md`)
is that "an agent that can code" ≠ "adopt a coding agent" — code capability is a
**tool inside our existing LiteLLM harness**, provider-agnostic by construction.
Phase 1 (`execute_python`) already lives by this. Delegating repo-level work to an
*external* agent quietly abandons it. Instead, `run_coding_task` spins up an
instance of **our own harness** (`InvestmentAgent` / the streaming tool loop) with
a **coding toolset** (file read/write/edit + a test-run tool, reusing #90's
sandbox) and a coding system prompt, scoped to the isolated worktree, then commits
and opens the draft PR.

- **Provider-agnostic for free** — it *is* the LiteLLM harness; no second model
  stack, no vendor SDK.
- **Zero new external dependency** — no `opencode` binary, no OpenHands, no Docker.
- **Reuses everything** — permissions (`Ask`/tiering), scratchpad, compaction,
  telemetry, envelope wrapping — the coding sub-agent inherits the same spine.
- **Cost:** we must build the coding toolset (file edit tools + test runner) that
  the app doesn't have yet. That is Phase **4b** work and is bounded.

This slots into the same `CodingBackend` seam (§4): the concrete backend becomes a
`NirvanaHarnessBackend` rather than an `OpencodeBackend`. **4a is unchanged** —
the scaffold is backend-neutral either way.

### External-agent comparison (superseded, kept for the record)



| Axis | opencode (headless) | OpenHands (SDK/`openhands` runtime) |
|------|---------------------|-------------------------------------|
| Provider-agnostic | Yes — model-agnostic, configured per-run; matches our LiteLLM posture | Yes — LiteLLM-based under the hood |
| Invocation | **Headless CLI** (`opencode run …`) — a subprocess boundary, mirrors our stdio-MCP model | Python SDK / agent runtime, or Docker runtime |
| Isolation | We own it: run the CLI **inside a git worktree** we create | Ships its own Docker sandbox runtime (heavier; conflicts with "no Docker in desktop mode") |
| Dependency weight | A binary + a subprocess call; no Python dep added to the core | A substantial Python dependency tree (or Docker) |
| Output shape | Edits the working tree → we diff + open the PR | Same, but through its runtime abstraction |
| Fit with existing code | Reuses the **exact pattern** we just built for stdio MCP (#101): spawn a subprocess behind an injectable seam | Newer, richer, but pulls its own orchestration/runtime opinions into ours |

**Recommendation: opencode headless.** It is a subprocess boundary — the same
shape as the stdio-MCP transport shipped in Phase 3b — so it inherits our
per-call-spawn, seam-injected, mock-in-tests approach with no new runtime
philosophy. OpenHands' Docker runtime directly contradicts the epic's "no Docker
requirement in desktop mode" out-of-scope line and adds far more surface. We keep
OpenHands as a swappable backend (the seam makes this cheap) if opencode proves
insufficient.

## 3. Tool contract

```
run_coding_task(task: str, base_branch: str = "main") -> {summary, branch, pr_url, diff_stat}
```

- **Classification:** `DESTRUCTIVE`. Routes to `Ask` via the existing
  `permissions.resolve()`; no allow-list entry ships.
- **Dev-mode gate:** resolved through `config_manager` as
  `agent.coding_tasks_enabled` (env `NIRVANA_CODING_TASKS` → `config.json` →
  default **False**). When off, the tool is **not registered** into the pool at
  all (so the model can't even see it), mirroring how absent capabilities are
  hidden. When on, it registers and still requires `Ask`.
- **Isolation:** create a git worktree at `~/.nirvana/coding-tasks/<uuid>/` off
  `base_branch` (reuse the worktree discipline from `superpowers:using-git-worktrees`).
  The external agent only ever touches that worktree.
- **Output:** commit the worktree changes on a `agent/<slug>` branch, push, open a
  **draft** PR (`gh pr create --draft`), return the PR URL + diff stat. Never
  merge, never touch the user's checked-out branch.

## 4. The delegation seam (testability)

```python
class CodingBackend(Protocol):
    async def run(self, task: str, workdir: Path) -> CodingResult: ...

class OpencodeBackend:  # concrete; spawns `opencode run` in workdir
    ...
```

`run_coding_task`'s handler takes an injected `CodingBackend` (default
`OpencodeBackend`). Tests pass a fake backend that writes a file into the
worktree — so the whole tool (gate → worktree create → delegate → commit →
draft PR) is TDD-able **without** invoking a real coding agent or opening a real
PR (the git/PR steps are themselves seam-injected). This is the identical
strategy used for stdio MCP in #101.

## 5. Phasing

- **4a — harness scaffold (buildable now):** the `run_coding_task` tool,
  DESTRUCTIVE + dev-mode gate (hidden when off), worktree create/cleanup, the
  `CodingBackend` seam, commit + **draft**-PR contract — all TDD with a fake
  backend and injected git/PR ops. Delivers the complete, safe boundary.
- **4b — concrete `NirvanaHarnessBackend` (follow-up, per §2 Option C):** run an
  instance of our own harness with a coding toolset (file read/write/edit + a
  test-run tool built on #90's sandbox) and a coding system prompt, scoped to the
  worktree. Bounded work: the tool boundary and worktree/PR plumbing already
  exist from 4a; 4b adds the coding tools + the backend that drives the harness.
  Its own PR because it introduces real side effects. (`OpencodeBackend` stays a
  possible alternate behind the same seam.)

## 6. Open questions for the owner

1. Confirm **opencode** over OpenHands (or defer 4b until you've picked).
2. Default location `~/.nirvana/coding-tasks/` and branch prefix `agent/` OK?
3. Draft PR requires a GitHub remote — acceptable that `run_coding_task` is
   GitHub-only (vs. also supporting a local-only patch artifact)?
```

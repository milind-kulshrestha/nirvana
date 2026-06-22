# Workflow Hardening — Design & Build Record

**Date:** 2026-06-19
**Status:** Built (full pass). Horizon items are future phases.

## Goal

Turn the de-facto development loop into a system that is hard to drift out of,
*without* hard blocks (they re-create the friction we're removing). The loop:

```
use the app → log usage (human + agent) → bug/feature surfaces → open issue
   → deep grilling/interview → file → epic → build (TDD) → review → ship
```

## Design decisions (from the brainstorm)

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Lock-in strength | **Soft guidance** | Hard blocks were the top reported friction. Lock-in comes from making the right path the easiest, most visible one — not from blocking. |
| CLAUDE.md protection hook | **Removed** | It blocked the very "keep CLAUDE.md current" goal; Claude now maintains it, user reviews the diff. |
| Execution | **Full pass** | Build hooks + orchestrator + skills + docs in one go. |

## The soft-lock mechanism

Three layers, none of which block:

1. **`/flow` — the front door.** One command to run when you don't know what to
   run. It tracks stage in `.nirvana-flow.json` and always ends with exactly one
   NEXT action + the literal command. It *conducts* the existing skills
   (`analyzing-human-logs`, `analyzing-agent-logs`, `superpowers:test-driven-development`,
   `/ship`); it does not reimplement them.
2. **`flow_status` SessionStart hook.** Prints the active stage + NEXT at the top
   of every session (stdout → session context). The workflow is in view after
   every `/clear`, every restart — the thing that keeps you from straying.
3. **CLAUDE.md `## Workflow` section.** The loop is documented first-class, so a
   cold agent adopts it too.

Deviating is allowed and visible: jump stages if you want, but `/flow` and the
banner keep showing the *right* next step, so drift is a deliberate, seen choice
rather than the default.

## Pipeline stages (`.nirvana-flow.json`)

`intake → grill → filed → building → review → ship` (+ `idle`). Schema and
dispatch documented in `.claude/commands/flow.md`. The state file is per-user and
git-ignored.

## Hook changes (`~/.claude/hooks`, wired in `~/.claude/settings.json`)

| Hook | Change | Why |
|------|--------|-----|
| `format_on_save.py` | Dropped `ruff check --fix`; `ruff format` only | `--fix` stripped just-added imports (F401) and f-string prefixes (F541) mid-edit. Lint is a CI concern. |
| `protect_claude_md.py` | **Removed** | Hard-blocked all CLAUDE.md edits, fighting the maintenance goal. |
| `emoji_remover.py` | Now blocks only **net-new** emoji (diff old vs new), not whole-file scan | Pre-existing emoji (e.g. checkmark plan markers) no longer blocks an unrelated edit. |
| `flow_status.py` | **Added** (SessionStart) | Surfaces the active workflow stage every session — the soft lock. |
| deny-list globs | `*key*` / `*_key*` / `*-key*` / `key*` → precise (`*.key`, `*.pem`, `id_rsa`, …) | The broad globs blocked innocuous files like `ApiKeysPage.jsx`. |

Kept as-is: `clean_commit_guard`, `github_issue_guard`, `secret_leak_guard`
(real guards, low friction), and the `wow-peasant` sound hooks.
`sync_docs_on_start.py` exists on disk but is **not wired** — left untouched.

## Skill / command changes

- **`/flow`** (new) — orchestrator + state machine.
- **`/ship`** — added Step 0 workflow reconcile + soft issue-link gate, `Closes #N`
  in the PR body, and a flow-state update. Tests-green remains the one firm gate.
- **`/orient`** — reads `.nirvana-flow.json` so context rebuilds include stage.
- **`/autodoc`** — regenerates `.codesight/` and scopes doc updates to what changed.
- **`analyzing-agent-logs`** — mandatory scope-confirm preflight (echo
  SURVEY-vs-FOCUSED + conversation id; never silently fall back). Fixes the
  "ran survey when I wanted one conversation" / "C-27 vs C-31" misfires.
- **`analyzing-human-logs`** — focused-mode match confirmation before grilling.

## On the Horizon (future phases, not built)

These extend the loop once the core is in daily use:

1. **Autonomous issue→merged-PR burndown.** `/flow burn <epic>`: for each child
   issue in priority order, ground → RED → GREEN → full suite + lint → PR →
   merge on green → next, stopping only on a two-attempt failure (file a blocker
   comment, continue). Tracked via the Task tools as a queue.
2. **Parallel subagents per slice.** Fan out independent slices of a phase to
   subagents on their own worktrees/branches; an integrator agent rebases,
   resolves conflicts, runs the full suite, and assembles one grouped PR.
3. **Self-hardening test/regression guard.** Every root-caused bug gets a
   regression test first (already the TDD rule); a loop iterates against the
   suite and auto-retries transient edit/whitespace failures.

## Consolidation into the repo (2026-06-19, follow-up)

Made the repo the self-contained home for the toolkit, non-destructively
("keep a copy" — nothing lost, other repos keep working):

- **Copied** the 13 global-only commands (`arch-review`, `arewedone`, `bugs`,
  `cc`, `commit`, `docs`, `orient`, `perf-check`, `preflight`, `rebase`, `ship`,
  `ui-review`, `worktree`), the 2 global skills (`excalidraw`, `shadcn-ui`), and
  the 6 active hook scripts into `.claude/`. The global copies of the commands /
  skills are kept, so they still work in other repos.
- **Deduped**: deleted the 9 redundant global command duplicates that already had
  a repo copy (`autodoc` [stale global], `changelog`, `now-what`, `optimize`,
  `prep`, `reference`, `review`, `start`, `status`). The repo copy is the survivor.
- **Hooks**: scripts mirrored into `.claude/hooks/` (+ a README), but the active
  wiring stays **global** so the safety guards protect every repo and don't
  double-fire. To run them project-local on a fresh clone, wire them in a
  committed `.claude/settings.json` (see `.claude/hooks/README.md`).

Repo `.claude/` now holds 24 commands, 6 skills, 6 hook scripts. Global
`~/.claude/commands/` keeps the 13 unique helpers (deduped of the 9 copies).

## Verification

- `settings.json` validated as JSON after edits.
- `flow_status.py`, `emoji_remover.py` (net-new pass + block), `format_on_save.py`
  smoke-tested.
- CLAUDE.md edited successfully (confirms the protect-hook removal).

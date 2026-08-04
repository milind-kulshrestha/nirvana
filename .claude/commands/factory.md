---
description: Drain ONE epic's child issues to draft PRs — two human gates (brief, green tests), then a capped autonomous worktree swarm
allowed-tools: Read, Write, Glob, Grep, Agent, Bash(git status:*), Bash(git branch:*), Bash(git log:*), Bash(git diff:*), Bash(git rev-parse:*), Bash(git worktree:*), Bash(git checkout:*), Bash(git fetch:*), Bash(git pull:*), Bash(git push:*), Bash(gh issue list:*), Bash(gh issue view:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(python -m pytest:*), Bash(npx vitest run:*), Bash(cat:*), Bash(ls:*), Skill
---

# `/factory` — the epic drain line

The middle sibling. `/flow` drives **one item** with human gates at every
stage; `/loop` drains the **whole backlog** with no per-item stops. `/factory`
drains **one epic's child issues** behind exactly **two human gates** — the
contract grill and the test gate — then swarms the stories autonomously to **draft**
PRs, same isolation contract as `/loop`.

Use it when an epic has been grilled and its children are ready to build as
one batch. Design + locked decisions (D1–D7):
`docs/plans/2026-08-02-harness-parity-and-factory-line-design.md`.

```
/factory <epic#>          /factory go                     autonomous
   │                          │                                │
   ▼                          ▼                                ▼
load epic + children → GATE 1: contracts → GATE 2: full test → drain ≤3 agents
lock source→xform→surface  (approve)        suite green (D1)   → draft PRs (D3)
                                        red = STOP           → batch summary
```

## Locked decisions (do not re-litigate)

- **D1** — batch test gate **upfront**: the full suite runs once before any
  dispatch; red tests block the drain entirely. The factory never builds on
  a red base.
- **D2** — stories are the epic's **existing child issues**. The factory does
  not synthesize stories; missing/ungrilled children are a gate-1 finding.
- **D3** — **draft PRs only**; merging stays human.
- **D4** — concurrency **3**.
- **D5** — **no dependency DAG** in v1: children drain in listed order,
  independence assumed. A child that needs a sibling merged first is marked
  `blocked` at gate 1, not modeled.
- **D6** — the brief lives in the **state file**; write a separate plan doc
  only when the epic is design-heavy and one doesn't already exist.
- **D7** — state is **raw JSON** at `.nirvana-factory.json` (git-ignored,
  conductor-owned). No schema layer: the writer is the agent, not Python.

## State schema (`.nirvana-factory.json`)

```jsonc
{
  "phase":       "brief|testing|draining|review|idle",
  "epic":        200,
  "epic_title":  "short label",
  "concurrency": 3,
  "base_sha":    "tested origin/main commit, or null before gate 2",
  "test_gate":   {"backend": "pending|green|red", "frontend": "pending|green|red", "ran": "ISO-8601"},
  "queue":       [209, 210],              // child issue #s not yet dispatched
  "items": {
    "208": {
      "title":    "short label",
      "contract": {                        // locked at gate 1 — the build+test spec (grill, step 4)
        "data_bearing": true,              // false → source/transform/conventions = "n/a"
        "source":     "raw location · live | cached(TTL) · rate/cost/permission limits",
        "transform":  "min compute to make actionable · reconcile? (numeric recon + cached-vs-live label) · stale | missing | offline",
        "surface":    "decision supported · confidence/caveat labels · success | empty | error states",
        "conventions":"finance math the agent must NOT guess — return type, window basis, units, universe, TTM/GAAP",
        "params":     "pinned defaults — lookback, thresholds, weights, tie-break, sort, rounding",
        "reuse":      "existing tool/component/formatter to extend; shared schema to honor",
        "open_q":     []                   // unanswered questions; non-empty at go → status blocked
      },
      "status":   "queued|building|pr-open|blocked|failed",
      "worktree": "/abs/path",
      "branch":   "feat/...",
      "pr":       214,                    // or null
      "agent":    "agent-id-or-name",
      "note":     "blocker reason / last summary line",
      "updated":  "ISO-8601"
    }
  },
  "brief":   "2-4 sentences: what this epic ships and what done means",
  "updated": "ISO-8601"
}
```

After any change, write the **whole file** with updated `phase`, item fields,
and `updated`. It is the single source of truth for the SessionStart banner
(`factory_status.py`) and `/factory status`.

## Dispatch by argument

### `/factory` (no argument) — orient
1. Read `.nirvana-factory.json`. Missing or `phase:"idle"` → print "No active
   factory line. Start one with `/factory <epic#>`." and stop.
2. Reconcile against reality before trusting the manifest: `gh pr list --state
   open --json number,headRefName`, `git worktree list`.
3. Print the dashboard: epic, phase, one counts line
   (`building / queued / pr-open / blocked / failed`), blocked or failed items
   with reasons, test gate state, and **NEXT** (the one action, with the exact
   command).

### `/factory <epic#>` — GATE 1: load, grill, brief, STOP
1. Refuse to start if a line is already active (phase not `idle`) — finish or
   abandon it first (`/factory done`). Also refuse if `.nirvana-loop.json`
   shows an active swarm touching the same issues.
2. `gh issue view <epic#> --json title,body,labels` — must carry the `epic`
   label. Parse the children task list (`- [ ] #N` lines). No children → stop:
   the epic needs stories filed first (D2).
3. For each child, `gh issue view N --json title,body,state`. Drop closed
   children and any with an existing open PR or branch (de-dupe vs
   `gh pr list` + `git branch --list` — same rule that keeps /flow and /loop
   from colliding).
4. **Contract grill:** for each surviving child, lock its `contract` block
   (state schema above) so the swarm never falls back on general finance
   knowledge. First the buildable-cold floor — acceptance criteria present,
   spec unambiguous, no hidden sibling dependency (D5). Then the
   source→transform→surface interview:
   - Classify `data_bearing`. If false (a keyboard shortcut, a restyle),
     `source`/`transform`/`conventions` = `"n/a"`; still lock the rest.
   - Walk the seven fields. Where the issue body answers one, fill it and
     confirm; where it is silent or hand-wavy, append the question to `open_q`
     — a question for the user, never a silent judgment call.
   - `conventions` is the highest-rework field: pin the finance math the agent
     must not guess (return type, window basis, units, universe, TTM vs
     annual) — a wrong convention ships looking correct.
5. Write the state file: `phase:"brief"`, epic, brief, full queue, items all
   `queued` each carrying its locked `contract` block, `base_sha:null`, test_gate
   pending.
6. **STOP and print the brief**: epic one-liner, then per child one line + its
   contract and any `open_q`, and
   `NEXT: answer the open questions, then /factory go`.
   Do not dispatch anything. This stop is the gate — the user's `go` approves
   the contracts, not just the story list.

### `/factory go` — GATE 2: test gate, then drain
1. Requires `phase:"brief"` (or `"testing"` after a red gate). Set
   `phase:"testing"`.
2. **Pin and test the exact base (D1):** `git fetch origin main`, set
   `base_sha=$(git rev-parse origin/main)`, and require both `git rev-parse HEAD`
   = `base_sha` and a clean worktree. If either check fails, STOP: `NEXT: run
   /factory go from a clean checkout at origin/main.` Then run the full suite
   once on that checkout:
   - backend: `python -m pytest` from `backend/` with `SINGLE_USER_MODE=true`
   - frontend: `npx vitest run` from `frontend/`
3. **Any red** → record `test_gate`, keep `phase:"testing"`, print the
   failures, and STOP: `NEXT: fix on main via /flow, then /factory go to
   re-run the gate.` The factory never dispatches on red — pre-existing
   failures would be unattributable to the swarm's diffs.
4. **All green** → record `base_sha` with `test_gate`, set
   `phase:"draining"`. Before
   dispatching each story, check its `contract.open_q` is empty; if not, mark
   it `status:"blocked"`, `note:"contract incomplete — N open questions"` and
   skip it (no worktree). An unlocked contract never reaches the swarm; the
   rest drain. Then dispatch.

**Dispatching (the /loop contract + the worktree fix):**
- For each story, **pre-create the worktree yourself** — never rely on
  `isolation:"worktree"` (it has silently shared the main checkout before;
  see the 2026-07 /loop incident):
  ```
  git worktree add .claude/worktrees/factory-<N> -b <feat|fix>/<slug> <base_sha>
  ```
- Dispatch up to `concurrency` agents via
  `Agent(subagent_type:"general-purpose", run_in_background:true)` with the
  build brief below. Record agent id + worktree + `status:"building"`.
- As each completes, reconcile its one-line result before updating the
  manifest:
  - A claimed PR must pass `gh pr view <url> --json
    number,url,state,isDraft,body,headRefName`: it exists, is open and draft,
    its head matches the recorded branch, and its body contains `Closes #N`.
    Only then record `status:"pr-open"` + PR#.
  - A valid `BLOCKED` result becomes `status:"blocked"` + reason.
  - No result, a failed/cancelled agent, malformed output, or a PR that fails
    verification becomes terminal `status:"failed"` + reason — never leave it
    `building` and do not retry it automatically.
  Then dispatch the next queued story. Never exceed `concurrency` in flight.
- Queue empty + nothing in flight → `phase:"review"`, print the batch
  summary: PRs opened (URLs), stories blocked or failed (reasons). v1 prints in
  chat; the published ship report is #209.

**The build brief (what each dispatched agent receives):**
- "Your worktree is `<abs path>` on branch `<branch>`, cut from tested base
  `<base_sha>`. **Your first action is `cd <abs path>`.** Never touch the main
  checkout. Work **only** on GitHub issue #N." Include issue title + full body.
- **Build to the locked contract** (paste the child's `contract` block): honor
  `source`/`transform`/`conventions`/`params`/`reuse` exactly — do **not**
  substitute general finance knowledge. The `surface` empty/error/stale states
  and the `transform` reconciliation are **acceptance conditions**: write them
  as RED tests first.
- **Load standing law before code** — the `nirvana-*` skills for what you
  touch: `Skill(nirvana-architecture-contracts)` and
  `Skill(nirvana-non-negotiables)` always; `Skill(nirvana-frontend-design)`
  for UI; `Skill(nirvana-keyboard-shortcuts)` for shortcuts. Envelope wrapping,
  dual-mode SQLite/Postgres, config resolution, and the permission + StateLog
  pipeline are non-negotiable.
- **TDD:** `Skill(superpowers:test-driven-development)` — failing test first,
  then green, then refactor. Commit each tested slice.
- **Tests green before the PR:** backend `SINGLE_USER_MODE=true python -m
  pytest` from `backend/` (always `python -m pytest`, never bare `pytest` —
  worktree venv paths); frontend `npx vitest run` from `frontend/`.
- **Draft PR:** `gh pr create --draft --reviewer milind-kulshrestha`, body in
  `/ship`'s format (Summary / Changes / Testing / Risk) plus one `Doc impact:`
  line (updated docs, or "none — <why>"), ending `Closes #N`.
- **Scope + safety:** only issue #N, no extras. Blocked (ambiguous spec, no
  repro, unrelated red tests) → **STOP, report `BLOCKED: <reason>`, no PR, no
  guessing.**
- **Return exactly one line:** `#N → <branch> · PR <url> · tests green` or
  `#N → BLOCKED: <reason>`.

### `/factory status` — refresh mid-drain
Collect results from completed background agents, fold into the manifest,
re-print the dashboard. Manual companion to the SessionStart banner.

### `/factory done` — reconcile and clean up
For each item with a PR, `gh pr view <pr> --json state,mergedAt`:
- **Merged** → `git worktree remove <path>`, `git branch -d <branch>` (fall
  back to `-D` only for squash-merge refusals, warn first), drop the item.
- **Open / blocked / failed** → keep it. Never remove a worktree whose PR
  isn't merged.
All children merged/closed → check the epic's task list is ticked, then reset
the state file to `{"phase":"idle"}`.

### `/factory set key=value` — manual override
Edit individual manifest fields (e.g. `/factory set concurrency=2`).

## Rules

- **Two gates, then hands off.** Gate 1 = the user approves the per-story
  contracts. Gate 2 = the suite is green. After that: no per-story stops,
  drafts only, batch summary at the end.
- **Never dispatch on red or an untested base** (D1): gate and every worker use
  the same pinned `base_sha`. Never exceed `concurrency` (D4).
- **Pre-created worktrees only.** The brief always opens with the `cd`; the
  main checkout is off-limits to swarm agents.
- **Verify outcomes against GitHub.** A worker's PR claim is not state until the
  conductor confirms the open draft and `Closes #N`; missing results terminate
  as `failed`, never perpetual `building`.
- **Reuse, don't reimplement:** TDD → the superpowers skill; PR shape →
  `/ship`'s format; grilling idiom → the `analyzing-*` skills.
- **De-dupe vs /flow and /loop.** Skip any child with an existing branch or
  open PR; refuse to run two lines at once.
- Voice: terse analyst register, no emoji, cite `path:line`. Match `/flow`.

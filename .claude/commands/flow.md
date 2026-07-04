---
description: Workflow front door — drive the use→log→issue→grill→build→ship loop and track stage state
allowed-tools: Read, Write, Glob, Grep, Bash(git status:*), Bash(git branch:*), Bash(git log:*), Bash(git diff:*), Bash(git rev-parse:*), Bash(gh issue list:*), Bash(gh issue view:*), Bash(cat:*), Bash(ls:*), Skill
---

# `/flow` — the workflow front door

This is the **one command you run when you don't know what to run.** It tracks
where you are in the Nirvana development loop and always ends by telling you the
single next action. It guides; it never blocks (the SessionStart `flow_status`
hook surfaces the same state at the top of every session so the workflow stays
in view even after a `/clear`).

## The canonical loop

```
use the app
   │
   ▼
intake ── analyze logs (human Issue Log + agent turn logs) → candidate bugs/features
   │
   ▼
grill ─── deep interview on ONE item until an engineer could act on it
   │
   ▼
filed ─── grounded GitHub issue created (under an epic when it's multi-part)
   │
   ▼
building ─ branch + TDD: failing regression test (RED) → implement (GREEN) → refactor
   │
   ▼
review ── self-review the diff vs the issue's acceptance criteria
   │
   ▼
ship ──── /ship: tests green + issue linked → PR
```

State lives in `.nirvana-flow.json` at the repo root (git-ignored — it's your
personal working state). You own that file; `/flow` reads and writes it.

## State schema (`.nirvana-flow.json`)

```jsonc
{
  "stage":   "intake|grill|filed|building|review|ship|idle",
  "title":   "short human label for the item in flight",
  "issue":   123,            // GitHub issue number, or null
  "epic":    29,             // parent epic number, or null
  "branch":  "fix/...",      // working branch, or null
  "next":    "one imperative sentence — the single next action",
  "reviewed": "criteria 1-3 met; no debug artifacts; scope matches #N", // review outcome, or null
  "passes":  {                // de-risking passes run on this item (see /pass)
    "blindspot": {"at": "2026-07-04T18:20:00Z", "artifact": null},
    "plan":      {"at": "…", "artifact": "docs/plans/2026-07-04-x.md"},
    "quiz":      {"at": "…", "artifact": ".flow-passes/108/quiz.html", "result": "passed"}
  },
  "updated": "2026-06-19T10:24:00Z"
}
```

`passes` is written by `/pass` (see `.claude/commands/pass.md`), read here.
Passes never advance `stage`; they de-risk the current one.

## Dispatch by argument

### `/flow`  (no argument) — orient
1. Read `.nirvana-flow.json` if it exists. If it doesn't, this is a fresh loop —
   print a one-line "No active item" and jump to the **intake** guidance below.
2. Reconcile state against reality before trusting it:
   - `git branch --show-current` and `git status --short`
   - if `issue` is set: `gh issue view <n> --repo milind-kulshrestha/nirvana --json number,title,state`
3. Print a terse panel: stage (with the loop rail, current stage bracketed),
   item title, issue/epic/branch, and **NEXT** — the one action to take now,
   with the exact command to run. When `passes` is non-empty, add one ledger
   line, e.g. `passes: blindspot [done] · plan [done] (docs/plans/…) · quiz —`.
   Nothing else.

### `/flow start` — begin a new cycle (intake)
Kick off intake. Ask the user which source to pull from, then **invoke the
matching skill** (don't reinvent it):
- hand-written notes → `Skill(analyzing-human-logs)` (triage mode)
- agent telemetry / tool problems → `Skill(analyzing-agent-logs)` (survey mode)
Set `stage:"intake"`. When a candidate is chosen, advance to **grill**.

### `/flow grill [<id|description>]` — deep interview
The non-negotiable step. **Never file an issue straight from a log line or a
one-liner.** Invoke `Skill(analyzing-human-logs)` in focused mode on the chosen
item — it carries the grilling discipline (restate, ground every behavior claim
in `path:line`, repro/acceptance criteria, split cramped items). Stay here until
you could write the issue with no guessing. Set `stage:"grill"`, `title:` the item.
Design unknowns bigger than the grill covers? `/pass interview`; "know it when
I see it" criteria? `/pass prototype`.

### `/flow file` — file the grounded issue
Only reachable once grilling is done. The skill drafts → checks for duplicates
(`gh issue list`) → **stops for explicit approval** → files. Capture the number.
If the work is multi-part, file under / create an epic and record `epic:`.
Set `stage:"filed"`, `issue:` the new number, then advance to **building**.
Before building on unfamiliar ground: `/pass blindspot`; for anything
multi-file: `/pass plan`.

### `/flow build` — implement under TDD
0. Soft gate: if `passes` has neither `blindspot` nor `plan`, warn once —
   "no de-risking pass ran on #N; /pass blindspot if this area is unfamiliar" —
   then proceed. While building, `/pass notes` keeps the deviation log.
1. Create the branch if needed (`fix/<slug>` or `feat/<slug>`); record `branch:`.
2. `Skill(superpowers:test-driven-development)`. For a bug, the first move is a
   **failing regression test that reproduces it** (RED) — so this class of bug
   can't silently return. Implement to GREEN, then refactor.
3. Set `stage:"building"`. When tests are green and the acceptance criteria are
   met, advance to **review**.

### `/flow review` — self-review before shipping
Diff vs the issue's acceptance criteria. Optionally
`Skill(superpowers:requesting-code-review)`. Confirm no debug artifacts, no
secrets, scope matches the issue. WRITE the outcome to the `reviewed` field of
`.nirvana-flow.json` — one terse line: which criteria are met, the
artifacts/secrets check, and scope confirmation. That line is the durable
handoff `/ship` reads instead of re-deriving the checks. Set `stage:"review"`,
then **ship**. Long build session? `/pass quiz` — merge only what you can
explain.

### `/flow ship` — open the PR
Soft gate: if `passes` has no `quiz` with `result:"passed"`, warn once —
"no passed quiz for #N; /pass quiz to verify you understand the change, or
proceed" — then proceed. `/pass pitch` if this PR needs buy-in.
Run the `/ship` command. It re-runs tests, verifies the issue link and clean
diff, and generates the PR description. When you create the PR, request review
from the repo owner: `gh pr create … --reviewer milind-kulshrestha` (or
`gh pr edit <n> --add-reviewer milind-kulshrestha` if the PR already exists).
On success set `stage:"ship"`.

### `/flow done` — close the loop
After merge:
1. **Clean up the merged branch.** Confirm the PR is merged
   (`gh pr view <n> --json state,mergedAt`), then return to `main` and prune the
   spent branch:
   - `git checkout main && git pull`
   - delete the local working branch: `git branch -d <branch>` (the `branch`
     field from state). Fall back to `-D` only if `-d` refuses because the merge
     was a squash; warn once before forcing.
   - delete the remote branch if it still exists: `git push origin --delete <branch>`
     (skip silently if GitHub already auto-deleted it on merge).
   Never delete a branch whose PR isn't merged.
2. Clear the item from `.nirvana-flow.json` (reset to
   `{"stage":"idle","branch":null,"issue":null,"next":"Run /flow start to pull the next item."}`,
   dropping `passes` with the rest). If you came from an epic with open
   children, keep `epic:` and set `next:` to grill the next child.
3. If `.flow-passes/<issue>/` exists, **offer** to delete it (scratch from
   this item's passes) — wait for a yes; never delete unprompted.

### `/flow next` — infer and advance
Look at git + issue + state and move to the next sensible stage, updating `next:`.

### `/flow set key=value …` — manual override
Edit individual state fields (e.g. `/flow set issue=131 branch=fix/cache`).

## Writing state

After any stage change, **write the whole `.nirvana-flow.json`** with the updated
`stage`, `next`, and `updated` (ISO-8601). Keep `next` a single imperative
sentence ending in the literal command to run — that sentence is what the user
and the SessionStart banner read.

## Rules

- **Guide, never block.** If the user wants to jump stages, let them — just
  update state and warn once if a precondition (grilled? issue linked? tests
  green?) is skipped. The soft lock is that `/flow` always shows the *right* next
  step; deviating is allowed but visible.
- **Reuse the skills, don't reimplement them.** Intake and grilling live in
  `analyzing-human-logs` / `analyzing-agent-logs`; TDD in the superpowers skill;
  PR prep in `/ship`; de-risking passes in `/pass`. `/flow` is the conductor,
  not the orchestra.
- **One next action.** End every `/flow` run with exactly one NEXT line. No menus.
- Voice: terse analyst register, no emoji, cite `path:line`. Match `/now-what`.

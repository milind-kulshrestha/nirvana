---
description: Parallel swarm sibling of /flow — drain open issues to draft PRs with a capped swarm of background worktree agents
allowed-tools: Read, Write, Glob, Grep, Agent, Bash(git status:*), Bash(git branch:*), Bash(git log:*), Bash(git diff:*), Bash(git rev-parse:*), Bash(git worktree:*), Bash(git checkout:*), Bash(git pull:*), Bash(git push:*), Bash(gh issue list:*), Bash(gh issue view:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(cat:*), Bash(ls:*), Skill
---

# `/loop` — the parallel swarm conductor

`/flow`'s throughput sibling. Where `/flow` drives **one** item through the loop
with human gates at every stage, `/loop` fans the whole **open-issue backlog**
out across a capped swarm of background agents — each isolated in its own git
worktree — and drives every issue to a **draft** PR in one session.

It is **autonomous**: no per-item stops. PRs open as **drafts only**, so nothing
merges without a human; a batch summary lands at the end. `/loop` is the
conductor — it never holds the agents' working context, only a thin manifest.

`/loop` and `/flow` share the same substrate (GitHub issues + git) and coexist.
The conductor de-dupes against existing branches/PRs so they never collide on
the same issue. Use `/flow` for careful single-item work; `/loop` to drain a
backlog.

## The model (why it scales)

The conductor's context stays **flat** no matter how big the backlog:

- Each build agent starts **cold** with a scoped brief — it does not inherit this
  session's conversation. All the expensive read/test/iterate context lives and
  dies inside that agent's own window.
- `isolation:"worktree"` gives each agent its **own checkout**, so concurrent
  edits/builds/test runs never collide. The only shared state is the issue
  tracker and one manifest file.
- Each agent returns **one summary line** (`#N → branch · PR url · tests green`,
  or `#N → BLOCKED: <reason>`) — not its transcript. N large contexts collapse
  into N short lines.
- Durable state lives in `.nirvana-loop.json`, not in context. It survives
  `/clear`; the SessionStart `loop_status` hook renders the dashboard.

```
/loop swarm
   │  gh issue list --state open  → queue (de-duped vs open PRs/branches)
   ▼
dispatch ≤3  Agent(isolation:"worktree", run_in_background:true)   ← per issue
   │            brief: issue#, acceptance criteria, TDD + test + draft-PR contract
   ▼
collect summaries on completion → update manifest → dispatch next from queue
   │
   ▼
queue empty + nothing in flight → phase:"review" → print batch summary
```

## State schema (`.nirvana-loop.json`)

Conductor-owned, repo root, git-ignored (your personal swarm state).

```jsonc
{
  "phase":       "intake|swarming|review|idle",
  "concurrency": 3,
  "queue":       [132, 133],            // open issue #s not yet dispatched
  "items": {
    "131": {
      "title":    "short label",
      "status":   "queued|building|tests-green|pr-open|blocked|merged",
      "worktree": "/abs/path/to/worktree",
      "branch":   "fix/...",
      "pr":       142,                  // PR number, or null
      "agent":    "agent-id-or-name",
      "note":     "blocker reason / last summary line",
      "updated":  "2026-06-26T10:24:00Z"
    }
  },
  "updated": "2026-06-26T10:24:00Z"
}
```

## Dispatch by argument

### `/loop`  (no argument) — orient
1. Read `.nirvana-loop.json` if it exists. If it doesn't, print "No active
   swarm" and jump to the **swarm** guidance below.
2. Reconcile against reality before trusting the manifest:
   - `gh issue list --repo milind-kulshrestha/nirvana --state open --json number,title`
   - `gh pr list --repo milind-kulshrestha/nirvana --state open --json number,headRefName`
   - `git worktree list`
3. Print a terse swarm dashboard — phase, then one line of counts
   (`queued / building / pr-open / blocked`), the blocked items with reasons, and
   **NEXT** (the one action to take now, with the exact command). Nothing else.

### `/loop swarm` — fan the backlog out (the core)
1. **Build the queue.** `gh issue list --repo milind-kulshrestha/nirvana --state
   open --json number,title,labels,body`. Drop epics / parent-tracking issues and
   any issue that already has an open PR or a matching local branch (de-dupe vs
   `gh pr list` + `git branch`). Write survivors to `queue`; set
   `phase:"swarming"`.
2. **Dispatch up to `concurrency` (default 3)** build agents, one per issue, via
   `Agent(subagent_type:"general-purpose", isolation:"worktree",
   run_in_background:true)` with the **build brief** below. Record each agent's
   id + worktree + `status:"building"` in the manifest.
3. **As each completes**, parse its one-line result into the manifest
   (`pr-open` + PR# / `blocked` + reason / `tests-red`), then dispatch the next
   queued issue until the queue drains. Never exceed `concurrency` in flight.
4. **When the queue is empty and nothing is in flight**, set `phase:"review"` and
   print the batch summary: PRs opened (with URLs), issues blocked (+reason), any
   red tests.

**The build brief (each dispatched agent receives this contract):**
- "You are in an **isolated git worktree** on a fresh branch off `main`. Work
  **only** on GitHub issue #N — nothing else." Include the issue title + full body
  + acceptance criteria (from `gh issue view N --json title,body`).
- Create the branch: `fix/<slug>` or `feat/<slug>`.
- **TDD:** `Skill(superpowers:test-driven-development)`. For a bug, the first move
  is a failing regression test that reproduces it (RED) → implement (GREEN) →
  refactor. Commit each tested slice.
- **Tests must be green before any PR:** backend `pytest` (run from `backend/`
  with `SINGLE_USER_MODE=true`); frontend `npx vitest run` (from `frontend/`).
- **Open a draft PR:** `gh pr create --draft --reviewer milind-kulshrestha`, body
  in `/ship`'s format (Summary / Changes / Testing / Risk), ending `Closes #N`.
- **Scope + safety:** stay scoped to the issue — no "while I'm here" extras. If
  blocked (ambiguous spec, no repro, unrelated failing tests), **STOP and report
  `BLOCKED: <reason>` — do not open a PR or guess.**
- **Return exactly one line:** `#N → <branch> · PR <url> · tests green` **or**
  `#N → BLOCKED: <reason>`.

### `/loop intake` — autonomous batch intake (optional Phase A)
Feed the queue from logs first. Invoke `Skill(analyzing-human-logs)` /
`Skill(analyzing-agent-logs)` in survey mode to grill multiple candidates and
file N grounded issues in one pass. De-dupe via `gh issue list`. Autonomous —
print one batch summary instead of stopping per item. Then run `/loop swarm`.

### `/loop status` — refresh the swarm
Collect results from any completed background agents, fold them into the
manifest, and re-print the dashboard. The manual companion to the SessionStart
hook (use it to poll mid-swarm).

### `/loop done` — reconcile and clean up
For each item with a PR, check `gh pr view <pr> --json state,mergedAt`:
- **Merged** → prune the branch and remove its worktree
  (`git worktree remove <path>`, then `git branch -d <branch>`; fall back to `-D`
  only if the squash-merge makes `-d` refuse, warn once before forcing). Drop the
  item from the manifest.
- **Still open / blocked** → keep it in the manifest.
Never remove a worktree or branch whose PR isn't merged. When everything is
merged/closed, reset to `{"phase":"idle","queue":[],"items":{}, ...}`.

### `/loop set key=value …` — manual override
Edit individual manifest fields (e.g. `/loop set concurrency=5`).

## Writing state

After any change, **write the whole `.nirvana-loop.json`** with updated `phase`,
per-item `status`/`pr`/`note`, and `updated` (ISO-8601). The manifest is the
single source of truth the dashboard and `/loop status` read.

## Rules

- **Autonomous, but drafts only.** File issues, build, and open PRs without
  per-item stops — but PRs are **always drafts**; merging stays human. Surface a
  batch summary at the end, never a per-item prompt.
- **Cap the swarm.** Never exceed `concurrency` agents in flight (default 3). As
  slots free, pull the next from `queue`.
- **Reuse the skills, don't reimplement them.** Intake → `analyzing-*`; TDD →
  the superpowers skill; PR prep → `/ship`'s format. `/loop` is the conductor.
- **Keep the conductor's context flat.** Collect summary lines, not transcripts.
  All heavy work stays inside the isolated agents.
- **De-dupe vs `/flow`.** Skip any issue that already has an open PR or branch so
  the two workflows never collide.
- Voice: terse analyst register, no emoji, cite `path:line`. Match `/flow`.

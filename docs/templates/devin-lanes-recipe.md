# Devin CLI lanes — dispatch recipe

Devin CLI (`/Users/mk/.local/bin/devin`, [docs.devin.ai/cli](https://docs.devin.ai/cli))
runs in two **bounded** lanes on the factory line: a **review lane** that grades
draft PRs against their issue's acceptance criteria, and a **grunt lane** for
mechanical chores. This file is the source of truth for how it is dispatched.
It comes from the harness-parity design doc
(`docs/plans/2026-08-02-harness-parity-and-factory-line-design.md`, G4) and
issue #210.

## Guardrails (G4 — do not cross)

- **Output is comments and draft PRs only.** The review lane posts PR comments.
  The grunt lane opens **draft** PRs. Never a non-draft PR.
- **Never merges.** Merging stays with the human. Devin has no merge authority
  in either lane.
- **Never design-sensitive stories.** No vision, brand, data-model, UX, or
  API-shape decisions — those ride `/flow`'s human gates. Devin only touches
  work whose contract is already locked (a merged/draft PR to review, a
  mechanical sweep with an obvious right answer).
- **Read-and-report on merged PRs.** When the target is an already-merged PR
  (e.g. calibration), Devin's findings go into a written verdict, **not** as
  comments on that merged PR.
- **Non-interactive only.** Always `-p` (print/exit); never an interactive
  session on the line. Cap each dispatch at 10 minutes — a hang or CLI error is
  a recorded outcome, not a blocker.

## Review lane

After the factory opens a draft PR for issue #N, dispatch Devin to review that
PR against #N's acceptance criteria; paste the findings back as a PR comment.

### Command

```bash
# From the repo root. PR=<pr-number>  ISSUE=<issue-number>
devin -p --permission-mode dangerous --model opus --respect-workspace-trust false \
  --prompt-file <(REVIEW_PROMPT PR ISSUE) \
  > /tmp/devin-review-$PR.md

gh pr comment "$PR" --body-file /tmp/devin-review-$PR.md
```

The review needs `gh pr diff` / `gh issue view`, which are exec/network calls.
Calibration (issue #210) proved the safe modes reject those in non-interactive
`-p` mode: `auto` and `accept-edits` both refuse, and `smart` is not available on
this account (falls back to normal). Only `dangerous` runs them headlessly. This
is acceptable here **only because the review lane is read-only** — the prompt
forbids edits/merges, and the comment is posted by `gh`, not by Devin, so the CLI
never gets repo write, merge, or push scope. If Devin ever needs to *edit* on the
review lane, that is a different task — do not reuse `dangerous` for it.

### Prompt template (`REVIEW_PROMPT`)

```
You are reviewing a pull request against its GitHub issue's acceptance criteria.
Output a PR review comment in markdown. Do not merge, approve, or modify anything.

PR: #{PR}
Issue: #{ISSUE}

Steps:
1. Read the issue body and extract its explicit acceptance criteria as a checklist.
2. Read the PR diff (`gh pr diff {PR}`) and its description.
3. For each acceptance criterion, mark met / not-met / unclear, citing the file
   and line in the diff that satisfies (or fails) it.
4. List any correctness bug, missing test, or contract violation you find that
   the criteria did not name. Cite path:line. If none, say so.
5. End with a one-line verdict: SHIP / NEEDS-WORK / BLOCKED, with the single
   most important reason.

Be terse. Ground every claim in a path:line. Do not invent files. This repo's
contracts live in CLAUDE.md and .claude/skills/nirvana-architecture-contracts;
flag envelope-wrapping, dual-mode, permission-pipeline, and theme-token
violations specifically.
```

## Grunt lane

Mechanical chores with an obvious right answer: doc-sync sweeps (regenerate
`.codesight`, reconcile stale doc paths), test backfill for an existing
untested function, lint/dependency chores. Output is a **draft** PR.

### Command

```bash
# From the repo root, on a fresh branch cut from main.
git switch -c chore/<slug>
devin -p --permission-mode accept-edits --model opus \
  --prompt-file <(GRUNT_PROMPT TASK)
# Devin edits the working tree only. You review, then:
git add -A && git commit -m "chore: <slug>"
gh pr create --draft --reviewer milind-kulshrestha
```

`accept-edits` lets Devin edit files in the worktree but not run merges or push.
The branch, commit, and **draft** PR are opened by the human/factory, never by
Devin — this keeps the never-merge guardrail structural, not just instructed.

### Prompt template (`GRUNT_PROMPT`)

```
You are doing a bounded mechanical chore. Do only what the task states — no
refactors, no "while I'm here" extras, no design decisions. If the task turns
out to require a judgment call about behavior, API shape, or UX, STOP and report
"NEEDS DECISION: <what>" instead of guessing.

Task: {TASK}

Rules:
- Follow existing patterns in the file you touch; match its style.
- Do not merge, push, or open PRs. Leave changes in the working tree.
- Backend tests: `cd backend && SINGLE_USER_MODE=true python -m pytest`.
  Frontend tests: `cd frontend && npx vitest run`. Both must stay green.
- No emoji anywhere.
```

## Calibration

One trial before either lane joins the line for real: dispatch the **review
lane** against one already-merged PR, read-and-report only, and record an honest
verdict (useful / noisy / unsafe) with evidence on the driving issue. The
calibration verdict for #210 is recorded as a comment on that issue.

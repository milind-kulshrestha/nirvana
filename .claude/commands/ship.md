---
description: Validate branch and generate PR description
allowed-tools: Bash(git *), Bash(npm test *), Bash(npx *), Bash(grep *), Read, Glob
---

Prepare this branch for a pull request.

## Step 0 — Workflow reconcile (soft gate)
This is the `ship` stage of the `/flow` loop. Read `.nirvana-flow.json` if it
exists to recover the linked **issue** and **title**. If there is no linked
issue, ask which issue this PR closes (a PR should close one). These are
**soft gates** — surface anything missing and proceed once the user confirms;
never hard-block.

If `.nirvana-flow.json` carries a `reviewed` field, surface it and treat its
checks (acceptance criteria, debug-artifacts/secrets, scope) as already done —
do not re-derive them from scratch in the steps below. If it's empty or null,
note that `/flow review` was skipped and proceed anyway (soft gate).

If its `passes` map has no `quiz` entry with `result:"passed"`, warn once —
"no passed quiz for this change; run /pass quiz to verify you understand it,
or proceed" — then continue (soft gate, same as the others).

## Step 1 — Pre-flight validation
- Run the test suite. If tests fail, STOP and report failures. (Green tests are
  the one precondition worth holding the line on.)
- Check for console.log/debugger artifacts in staged files.
- Verify no .env or secret files are staged.
- Confirm the diff is scoped to the linked issue — flag any unrelated "while I
  was here" changes.
- **Doc-impact gate.** The PR body must carry a `Doc impact:` line — either the
  affected docs updated in this same diff, or `Doc impact: none — <why>`. If it
  is missing, STOP: update the docs or add the line before proceeding.

!`git diff --cached --name-only`

## Step 2 — Analyze the changes
Commits on this branch:
!`git log main..HEAD --oneline 2>/dev/null || git log origin/main..HEAD --oneline 2>/dev/null || echo "Could not compare to main"`

Change statistics:
!`git diff main..HEAD --stat 2>/dev/null || git diff origin/main..HEAD --stat 2>/dev/null || git diff HEAD~5..HEAD --stat`

## Step 3 — Generate PR description

Format the output as:

```markdown
## Summary
(2-3 sentences explaining WHAT changed and WHY)

## Changes
(Bulleted list of specific changes, grouped by area)

## Testing
(What was tested, how to verify)

## Risk Assessment
(What could break, migration steps if any)

Doc impact: (docs updated in this diff, or `none — <why>`)
```

End the PR body with `Closes #<issue>` (from Step 0) so the merge closes the
tracked issue automatically.

## Step 4 — Size check
If diff exceeds 500 lines, suggest how to split into smaller PRs.

## Step 5 — Final checklist
When `.nirvana-flow.json` has a `reviewed` field, the acceptance-criteria,
debug-artifact, secrets, and scope rows come from it — confirm against that
record rather than re-deriving; only re-check from scratch if it's absent.
- [ ] Tests pass
- [ ] No debug artifacts
- [ ] No secrets committed
- [ ] PR description is clear
- [ ] Changes are focused (single responsibility)
- [ ] PR closes its linked issue (`Closes #N`)
- [ ] PR body has a `Doc impact:` line (docs updated, or `none — <why>`)

## Step 6 — Update flow state
If `.nirvana-flow.json` exists, set `stage:"ship"` and `next` to the literal
next action (e.g. "Merge PR #N once approved, then run /flow done"). This keeps
the SessionStart banner and `/flow` in sync.

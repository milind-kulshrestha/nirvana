---
description: Rebuild working context after /clear
allowed-tools: Bash(git *), Read, Glob
---

Load my current working state into this conversation.

1. Git state:
   !`git branch --show-current`
   !`git log --oneline -5`
   !`git log main..HEAD --oneline 2>/dev/null || echo "No commits ahead of main"`
   !`git status --short`
   !`git diff --stat`

2. Workflow stage — read `.nirvana-flow.json` if present (the `/flow` state):
   stage, linked issue/epic, branch, and the recorded `next` action.

3. Active plan — find and read:
   !`ls -t docs/plans/*.md 2>/dev/null | head -1`
   Read the file found above. Identify which phase is done (✅ or "merged")
   and which is next (← NEXT or first unmarked phase).

3. If git is dirty, read the actual diff:
   !`git diff HEAD`
   If >200 lines, focus on files relevant to the active phase.

4. Read modified files from `git diff --name-only HEAD | head -10`.
   Note TODOs only if they relate to the active phase's deliverables.

After loading, give me a terse summary:
- Branch, HEAD sha, clean/dirty
- Active phase + status
- Next phase + its top deliverable
- What the current diff is doing (if dirty)
- Blockers (if any)
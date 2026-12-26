# Claude Skills

Project-local slash commands available to Claude Code agents:

- `/arch-review` — Review architecture of specified path(s), or staged/unstaged git changes.
- `/arewedone` — Run structural completeness review
- `/autodoc` — Auto-Documentation Protocol
- `/bugs` — Use bug-finder agent to hunt for logical errors and potential runtime issues
- `/cc` — Create intelligent conventional commits based on conversation context
- `/changelog` — Update Changelog
- `/commit` — Create intelligent git commits based on conversation context
- `/docs` — Complete documentation workflow: review, implement fixes, and commit changes
- `/factory` — Drain ONE epic's child issues to draft PRs — two human gates (brief, green tests), then a capped autonomous worktree swarm
- `/flow` — Workflow front door — drive the use→log→issue→grill→build→ship loop and track stage state
- `/flow-kgb` — Summarize the current agent conversation and save it as a note in the Obsidian vault
- `/loop` — Parallel swarm sibling of /flow — drain open issues to draft PRs with a capped swarm of background worktree agents
- `/now-what` — Rebuild working context, then render + publish a Now-What progress report
- `/optimize` — Performance Optimization Analysis
- `/orient` — Rebuild working context after /clear
- `/pass` — De-risking passes for the /flow loop — blindspot, interview, prototype, references, plan, notes, quiz, pitch
- `/perf-check` — Check performance of specified files, or of staged/unstaged git changes.
- `/preflight` — Pre-commit scan for debug artifacts and code smells
- `/prep` — Project Context Snapshot
- `/rebase` — Rebase current branch onto remote upstream branch with smart stash handling
- `/reference` — Update Reference Documentation
- `/review` — Code Review with Project Context
- `/review-session` — UI Review Session
- `/ship` — Validate branch and generate PR description
- `/start` — Session Start
- `/ui-review` — Review UI/UX of specified files, or of staged/unstaged git changes.
- `/worktree` — Create a new git worktree that tracks the remote default branch

_Source: .claude/commands_

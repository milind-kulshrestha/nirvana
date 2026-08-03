# `.claude/hooks/` — mirrored hook scripts

These are version-controlled **copies** of the hooks that harden this workflow.
They are kept here so the repo is self-contained and portable.

## Where the hooks are actually wired

On this machine the hooks are **active from the global config**
(`~/.claude/settings.json` -> `~/.claude/hooks/`), NOT from this folder. That is
deliberate: the safety guards (`secret_leak_guard`, `clean_commit_guard`,
`github_issue_guard`) protect *every* repo you work in, not just this one, and
wiring the same hooks both globally and per-project would make them fire twice
(double-formatting, double-checks).

So: these files do nothing on their own. They are a mirror + a record.

## What each hook does

| Hook | Event | Purpose |
|------|-------|---------|
| `flow_status.py` | SessionStart | Prints the active `/flow` stage + next action (reads `.nirvana-flow.json`). The soft lock-in. |
| `loop_status.py` | SessionStart | Prints the active `/loop` swarm dashboard (reads `.nirvana-loop.json`). |
| `factory_status.py` | SessionStart | Prints the active `/factory` line dashboard (reads `.nirvana-factory.json`). |
| `format_on_save.py` | PostToolUse | `ruff format` (Python) / `eslint --fix` (JS). Format only — no import stripping. |
| `emoji_remover.py` | PostToolUse | Blocks NET-NEW emoji introduced by an edit. |
| `secret_leak_guard.py` | PreToolUse | Blocks writing real API/private keys into files. |
| `clean_commit_guard.py` | PreToolUse | Blocks Claude/Anthropic refs + emoji in commits. |
| `github_issue_guard.py` | PreToolUse | Blocks Claude/Anthropic refs in GitHub issues. |

## To activate these project-local (e.g. on a fresh clone / another machine)

1. Add a `hooks` block to a committed `.claude/settings.json` that points at
   `$CLAUDE_PROJECT_DIR/.claude/hooks/<name>.py`.
2. Make sure the same hooks are **not** also wired globally, or they double-fire.
3. Claude Code will prompt once to trust the project-defined hooks.

See `docs/plans/2026-06-19-workflow-hardening-design.md` for the rationale.

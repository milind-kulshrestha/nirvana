---
description: Summarize the current agent conversation and save it as a note in the Obsidian vault
allowed-tools: Read, Write, Bash(date:*), Bash(ls:*), Bash(git log:*), Bash(git diff:*), Bash(git status:*), Bash(git branch:*)
---

# `/flow-kgb` — debrief to Obsidian

Summarize the current conversation and file it as a timestamped note in the
Nirvana Obsidian vault. The "KGB" reports back to headquarters.

## Vault path

```
/Users/mk/Library/Mobile Documents/iCloud~md~obsidian/Documents/Mobile Cloud/Projects/Nirvana
```

## Steps

1. **Gather context.** Review the conversation history and git state:
   - What was the user's original request / goal?
   - What was actually done (files changed, commands run, decisions made)?
   - What's the current git state? (`git status`, `git log --oneline -5`, `git branch --show-current`)
   - Any unresolved issues, follow-ups, or open questions?

2. **Synthesize a summary.** Write a concise but information-dense note with:
   - **Goal** — one sentence on what the user wanted
   - **What happened** — bullet list of key actions and outcomes
   - **Files touched** — list of files created/modified with one-line descriptions
   - **Decisions** — any architectural or design choices made and why
   - **Follow-ups** — unresolved items, next steps, or open questions (if any)

3. **Write the note.** Create a markdown file at the vault path with:
   - **Filename:** `YYYY-MM-DD-HHMM-<short-slug>.md` (use `date +%Y-%m-%d-%H%M` for the timestamp)
   - **YAML frontmatter** with `date`, `tags: [agent-session, nirvana]`, and `summary` fields
   - The synthesized content below the frontmatter

   Template:
   ```markdown
   ---
   date: YYYY-MM-DDTHH:MM
   tags: [agent-session, nirvana]
   summary: "<one-line summary>"
   ---

   # <Session title>

   ## Goal
   <what the user wanted>

   ## What happened
   - <key action or outcome>
   - ...

   ## Files touched
   - `path/to/file` — <one-line description>
   - ...

   ## Decisions
   - <decision and rationale>
   - ...

   ## Follow-ups
   - [ ] <unresolved item or next step>
   - ...
   ```

4. **Confirm.** Print a one-line confirmation with the full path of the saved note.

## Rules

- Keep the note concise — this is a debrief, not a transcript. Aim for 20-40 lines.
- Use Obsidian-compatible markdown (wikilinks `[[note]]` are fine if referencing other vault notes).
- If the vault directory doesn't exist, warn the user and abort — don't create it.
- Skip empty sections (e.g., if no decisions were made, drop that heading).
- The slug in the filename should be kebab-case, 2-5 words, derived from the session's main topic.

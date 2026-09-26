---
description: Rebuild working context, then render + publish a Now-What progress report
allowed-tools: Bash(python3 scripts/now_what.py:*), Read, Glob, Grep, Bash(git status:*), Bash(git log:*), Bash(git diff:*), Bash(git branch:*), Bash(git rev-parse:*), Bash(git rev-list:*), Bash(git ls-files:*), Bash(git worktree:*), Bash(git add:*), Bash(git commit:*), Bash(git push:*), Bash(cat:*), Bash(head:*), Bash(wc:*), Bash(cp:*), Bash(curl:*)
---

# `/now-what` — context rebuild + progress report

Two outputs, one workflow:

1. **Context window for the agent (you).** Phase 1 below rebuilds your working
   context after a `/clear` or long compaction: git state, the canonical plan,
   the diff that's in flight, and the actionable TODOs in modified files.
2. **HTML report for the user.** The same context, plus your synthesised
   judgement (next best action, risks, success criteria), is rendered into a
   self-contained HTML document and published to gh-pages. The published report
   and the in-chat summary are kept in sync.

The Python orchestrator at `scripts/now_what.py` does the mechanical work
(git, template substitution). You do the judgement and the publish.

## Args

- `/now-what` — full run: gather → synthesise → render → publish
- `/now-what dry-run` — render the HTML but do not publish (still prints the
  in-chat summary; saves to `reports/now-what-latest.html`)

---

## Phase 1 — Gather raw context

Run:

```bash
!python3 scripts/now_what.py gather
```

The script prints a single JSON blob to stdout containing:

- `git`: branch, short_sha, commits_ahead/behind vs `origin/main` (or `main`),
  `is_clean`, `tree_state` ("Clean" or "Dirty · N files"), `modified_files`
  (tracked + untracked), `files_changed_count`, `lines_added`,
  `lines_removed`, `recent_commits` (last 5: sha + subject).
- `todos`: list of `{file, line, type, text}` for TODO/FIXME/HACK/XXX hits in
  modified files (capped at 30).
- `plan.source` + `plan.excerpt`: the first plan file found in this priority
  order: `docs/project/status.md`, `docs/status.md`, `docs/PROJECT_STATUS.md`,
  `PLAN.md`, `TODO.md`, `ROADMAP.md`. `excerpt` is the first ~4 KB.
- `evidence.git`, `evidence.todo_hits`: pre-formatted strings for the report
  footer.

**Read the entire JSON.** This *is* your rebuilt working context — do not skim.

## Phase 2 — Locate the plan (if Phase 1 didn't find one)

If `plan.source` is `null`, fall back to:

1. `docs/plans/` — read the newest dated file (filenames sort lexically).
2. Recent commit messages (already in `git.recent_commits`).
3. Branch name conventions (`feature/`, `fix/`, `phase-N/`).

You may also `Read` the plan file in full (not just the 4 KB excerpt) if the
excerpt cuts off mid-section.

## Phase 3 — Decide "now what" (synthesis)

Combine the raw context + plan into the judgement fields the template needs.
Be concrete: cite `path:line` rather than hedging, use verb-first imperatives
for actions, and prefer the *single* highest-leverage action over a broad
list.

### Synthesis schema

You will write a JSON object to `/tmp/now-what-ctx.json` that **merges** the
gather output with these added keys:

```jsonc
{
  // ...everything from `gather` stays as-is...

  "summary": {
    "headline":       "One sentence — the take. Max ~140 chars, ends with a period.",
    "current_focus":  "1–2 sentences. What the user is actively working on, grounded in the diff.",
    "next_action":    "One sentence. Single best next step with a concrete pointer (path:line)."
  },

  "plan_picture": {
    "current_phase":          "e.g. 'Phase 3 — ETF Dashboard polish'",
    "current_phase_progress": "Short sentence, ideally a count: '4 of 6 deliverables landed.'",
    "next_phase":             "Title of the next milestone",
    "next_phase_goal":        "One sentence on what shipping it means",
    "success_criteria":       "1–2 sentences, measurable when possible."
  },

  // Exactly 3 entries. Pad with {} if you have fewer; trim to top 3 if more.
  "actions": [
    {"title": "...", "detail": "Cite file:line.", "effort": "20 min|~2h|Half day|Decision",
     "tag":   "Unblocks demo|Phase 3|Phase 4 blocker|Polish|Docs"}
  ],

  // Exactly 3 entries. action is one of Edit|New|Delete|Move|Read.
  "files": [
    {"path": "src/...", "action": "Edit|New|Delete|Move|Read", "why": "One sentence."}
  ],

  // 0–2 entries. Drop entirely if no real risks. severity is Blocker|Watch|Open Q.
  "risks": [
    {"severity": "Blocker|Watch|Open Q", "title": "Noun phrase.",
     "detail":   "1–2 sentences. End with what would unblock it."}
  ],

  // Optional: override what `gather` collected for the recent-commit panel.
  "commits": [{"sha": "abc1234", "message": "..."}],

  // Augment the pre-filled evidence object. Keep the existing keys; add these.
  "evidence": {
    "plan_sources":   "docs/project/status.md (latest: Portfolio Tracking complete)",
    "files_skimmed":  "comma,separated,paths (max 5)"
  }
}
```

If a value is genuinely unknown, write `"—"` (em dash) — do not invent data.
The renderer colours chips automatically from `action` and `severity` strings.

## Phase 4 — Render

```bash
!python3 scripts/now_what.py render --input /tmp/now-what-ctx.json
```

Prints the path of the saved report (e.g. `reports/now-what-2026-05-17-1432.html`).
A copy is also written to `reports/now-what-latest.html` so the publish step and
any dashboards have a stable local path.

## Phase 5 — Publish to gh-pages (skip when `dry-run`)

Email is dead — `scripts/now_what.py send` is a disabled no-op (local mail has
no relay). Publish the rendered HTML to the `gh-pages` branch instead, following
`docs/templates/report/PUBLISHING.md`. Use a stable slug so the report keeps one
URL (e.g. `now-what`):

```bash
git worktree add /tmp/nirvana-pages gh-pages
cp reports/now-what-latest.html /tmp/nirvana-pages/now-what.html
# edit /tmp/nirvana-pages/index.html — add/update the <li> for now-what.html
git -C /tmp/nirvana-pages add now-what.html index.html
git -C /tmp/nirvana-pages commit -m "publish now-what report"
git -C /tmp/nirvana-pages push origin gh-pages
git worktree remove /tmp/nirvana-pages
```

Then **verify** before claiming it's live (Pages deploys lag 1-5 min):

```bash
curl -s -o /dev/null -w '%{http_code}' https://milind-kulshrestha.github.io/nirvana/now-what.html
```

Retry until it returns `200`. If it never does, the report is **not published** —
tell the user the last HTTP code and leave the file on disk
(`reports/now-what-latest.html`).

## Phase 6 — Confirm in chat

Always print this block — even on dry-run:

```
✓ Now-What
  saved:     reports/now-what-YYYY-MM-DD-HHMM.html
  published: https://milind-kulshrestha.github.io/nirvana/now-what.html  (or "(dry-run, not published)")
  status:    <HTTP 200 | not published — HTTP NNN>
```

Then a terse in-chat snapshot so the user gets the answer without opening the
published report:

```markdown
# Now What

## 30-second
- Focus: …
- State: <branch>, <ahead/behind>, <dirty/clean>
- Next: …

## Plan
- Current: …
- Next: …

## Top 3 actions
1. …
2. …
3. …

## Risks
- …

## What I looked at
- Git: …
- Plan: …
- Files: …
```

## Voice rules (match the Nirvana product voice)

- Terse, analyst-register. No marketing fluff, no emoji, no exclamation marks.
- Verb-first imperatives for actions ("Replace mock data", "Add ATR column").
- Title Case for headings, sentence case for descriptions.
- Cite `path:line`, never paste code.
- Ticker symbols and SHAs are uppercase / hex; do not prefix SHAs with `#`.

## Files this command touches

| Path                                            | Purpose                                |
|-------------------------------------------------|----------------------------------------|
| `scripts/now_what.py`                           | Orchestrator (gather/render; send is a disabled no-op) |
| `docs/templates/now-what/report.html`           | Self-contained template with placeholders |
| `docs/templates/now-what/report.example.html`   | Reference output (read-only)           |
| `docs/templates/report/PUBLISHING.md`           | gh-pages publish flow                   |
| `reports/now-what-YYYY-MM-DD-HHMM.html`         | Timestamped render — created           |
| `reports/now-what-latest.html`                  | Latest render — overwritten            |
| `/tmp/now-what-ctx.json`                        | Synthesised context blob — overwritten |

---
description: De-risking passes for the /flow loop — blindspot, interview, prototype, references, plan, notes, quiz, pitch
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(git log:*), Bash(git diff:*), Bash(git show:*), Bash(git branch:*), Bash(git status:*), Bash(gh issue list:*), Bash(gh issue view:*), Bash(gh pr list:*), Bash(gh pr view:*), Bash(cat:*), Bash(ls:*), Bash(mkdir:*), Skill
---

# `/pass` — optional de-risking passes

Companion to `/flow`. The loop moves an item through six stages; `/pass` is how
you buy down risk *within* a stage — find your unknown unknowns before touching
unfamiliar code, log deviations while building, prove you understand the diff
before merging. Every pass is optional, any pass can run at any stage, and
none of them ever blocks anything.

Cheap discovery beats expensive rework: every pass here is a low-cost way to
find out what you didn't know before it gets expensive to fix.

## The roster

| Pass | Fits stage | What it buys you |
|------|-----------|------------------|
| `blindspot` | grill, filed, building | your unknown unknowns in the area you're about to touch |
| `interview` | grill, filed | closes ambiguities one question at a time, architecture-first |
| `prototype` | grill, filed | react to a throwaway mock before anything is wired up |
| `references` | filed, building | extract semantics from source you want to imitate |
| `plan` | filed | reviewable implementation plan, decisions-first |
| `notes` | building | running log of decisions and deviations |
| `quiz` | review, ship | proof you understand the change before it merges |
| `pitch` | ship, done | shareable explainer for buy-in |

"Fits stage" is advisory. Running a pass out of stage is fine.

## Dispatch

### `/pass` (no argument) — orient
1. Read `.nirvana-flow.json`. If absent, print the roster table and stop.
2. Print the roster with two annotations per pass: `[done]` + timestamp (+
   artifact path) if it appears in the `passes` map, and `<- fits now` if the
   current `stage` is in its fits-stage list.
3. End with one NEXT line naming the single most useful pass for the current
   stage that hasn't run yet. No menus beyond the table.

### `/pass <name>` — run one pass
Run the named section below. On completion, do the **state write-back**
(bottom of this file) and end with one NEXT line.

## Passes

### `blindspot` — find your unknown unknowns

You are about to work in territory the user may not know. Your job is to make
their blind spots visible *before* they cost anything — and to leave them able
to prompt better than they could before the pass.

1. **Anchor (two questions, one message):** what are you about to do, and what
   do you already know about this area of the codebase? Calibrate everything
   that follows to the gap between the two. If flow state already names the
   issue, read it first (`gh issue view`) so you don't ask what's written down.
2. **Research — you do the digging, not the user:**
   - `.codesight/CODESIGHT.md` + `graph.md` for the touched area's structure
     and blast radius (import counts, high-impact files).
   - Module docs that gate the area (`docs/Harness/index.md` for
     `app/lib/agent/`, `docs/contributing/engineering-principles.md` always).
   - `git log --follow` on the files likely to change: prior attempts,
     reverts, churn.
   - `gh issue list` / `gh pr list` for adjacent or previously-closed work.
3. **Brief** — four sections, terse, every behavior claim cited `path:line`:
   - **Unknown unknowns**, ranked by likelihood of biting. Things the user
     didn't know to ask about, not a tour of the module.
   - **Potholes** — repo invariants that constrain this work (envelope
     wrapping, dual-mode SQLite/Postgres, permission pipeline, theme tokens,
     compaction — whichever actually apply).
   - **History** — what's been tried, reverted, or deliberately avoided here.
   - **Better prompts** — 3–5 concrete prompts the user could now give for
     this work that they couldn't have written before the pass. This is the
     deliverable; the brief exists to make these possible.
4. No artifact by default. If the brief is long enough that the user wants to
   keep it, offer to write it to `.flow-passes/<issue>/blindspot.md`.

### `interview` — close ambiguities before they change the architecture

The grill interrogates *what the problem is*; this interrogates *what the
solution should be*. Run it when the issue is filed but design unknowns remain.

- One question at a time. Prioritize questions whose answer would change the
  architecture; leave cosmetic ones unasked or batch them at the end.
- Prefer multiple choice with a recommendation first; open-ended is fine when
  choices would be fake.
- Before asking, check whether the code already answers it — don't ask the
  user things a `grep` settles. Cite `path:line` when a finding shapes a
  question.
- Stop when remaining unknowns wouldn't change what you build. End by
  restating every decision as a numbered list and getting one confirmation on
  the set.

### `prototype` — react to it before you wire it

For unknown *knowns* — criteria the user can only state when they see it
(visual design, layouts, interaction feel).

1. Invoke `Skill(superpowers:brainstorming)` to shape what's being explored if
   intent is still fuzzy; skip it if the ask is already concrete.
2. Build the cheapest thing that can be reacted to: a single self-contained
   HTML file with fake data in `.flow-passes/<issue>/` — never wired to the
   real app, no backend routes, no store changes. For visual work, produce
   2–4 deliberately different directions in one page so the user can react
   comparatively.
3. Honor the theme system even in mocks (shadcn semantic tokens) so the
   reaction transfers to the real implementation.
4. Iterate on the mock until the user says it's right; record what "right"
   turned out to mean — that sentence feeds `plan` or the issue's acceptance
   criteria.

### `references` — steal semantics, not lines

When the user can't describe what they want but can point at something that
does it: a vendored lib, another module in this repo, a URL, code in a
different language.

1. Ask for the pointer and what specifically to look for, if not given.
2. Read the source itself — the underlying code, not a description of it.
3. Extract the *semantics* worth copying: behavior, edge-case handling,
   interfaces, failure modes, ordering guarantees. Ignore syntax and style;
   the target idiom is this repo's, not the reference's.
4. Output a short requirements list — "the reimplementation must: …" — each
   item traceable to the reference (`path:line` or URL section). That list is
   the contract `build` implements against.

### `plan` — decisions first, mechanics last

Delegate: invoke `Skill(superpowers:writing-plans)`. Two house rules on top:

- **Lead with what the user is most likely to tweak** — data-model changes,
  new interfaces, anything user-facing. Bury mechanical refactoring at the
  bottom; the user trusts you on that part.
- Artifact goes to `docs/plans/YYYY-MM-DD-<topic>.md` (committed — the one
  durable pass artifact), and its path goes in the state write-back.

### `notes` — the deviation log

Start this at the top of `build`; it pays off when reality diverges from plan.

1. Create `.flow-passes/<issue>/implementation-notes.md` (mkdir as needed)
   with headings `## Decisions`, `## Deviations`, `## Edge cases found`.
2. From now on in this session: when an edge case forces a deviation from the
   plan, pick the conservative option, log one dated line under
   `## Deviations` (what changed, why, what was conservative about it), and
   keep going — don't stop to renegotiate the plan for survivable deviations.
3. Append-only. Re-running `/pass notes` re-arms the instruction and appends;
   it never rewrites history.
4. The file is git-ignored scratch. `pitch` and `quiz` read it; `/flow done`
   offers to delete it.

### `quiz` — prove you understand the change

After a long build session the agent has done more than the user realizes,
and a diff read gives only surface understanding. The user merges only after
passing.

1. Build an HTML report at `.flow-passes/<issue>/quiz.html`: context (what the
   area does), intuition (why this approach), what was done (grouped by
   behavior, not by file), what depends on existing code paths a diff read
   wouldn't show. Pull from the diff, the issue, and `implementation-notes.md`
   if present.
2. End the report with a 5–8 question quiz weighted toward behavior and
   consequences ("what happens if X", "why was Y not done") over trivia.
3. The user answers in chat. Grade honestly — a wrong answer means explaining
   the gap, not rounding up. Record `result: "passed"` only on a clean pass;
   otherwise `result: "failed"` and offer a retake after the explanation.
4. `/flow ship` and `/ship` warn (once, softly) when no passed quiz is
   recorded.

### `pitch` — package it for buy-in

1. Gather: the issue (problem statement), the plan if one exists, the
   prototype if one exists, `implementation-notes.md`, and the final diff.
2. Write `.flow-passes/<issue>/pitch.md`, ordered for a reader with zero
   context: demo/screenshot first if there is anything visual, then the
   problem, the approach in three sentences, what a reviewer will care about
   (including the deviations and why they were safe), and links to PR/issue.
3. One self-contained doc the user can drop in Slack. If they want HTML
   instead of markdown, same content, same location, `.html`.

## State write-back (every pass)

After a pass completes, update `.nirvana-flow.json`:

1. Ensure a `passes` object exists; write
   `passes.<name> = { "at": "<ISO-8601>", "artifact": <path or null> }`
   — plus `"result": "passed"|"failed"` for `quiz` only. Re-running a pass
   overwrites its entry.
2. Touch `updated`. Leave `stage`, `issue`, `branch`, `next` alone — passes
   never advance the loop; that's `/flow`'s job.
3. If there's no `.nirvana-flow.json` (pass run outside an active loop), skip
   write-back silently and say so in one line.

Scratch artifacts live in `.flow-passes/<issue>/` (use the issue number from
state; fall back to the branch slug, then `adhoc`). The directory is
git-ignored — never commit it, never let it into a PR diff.

## Rules

- **Advise, never gate.** Passes are bought, not imposed. The only teeth
  anywhere are warn-once lines in `/flow build`, `/flow ship`, and `/ship`.
- **Ground everything.** Behavior claims cite `path:line`, same bar as the
  grill. A blind-spot brief that isn't grounded is a vibe, not a brief.
- **Conductor, not orchestra.** `prototype` and `plan` delegate to their
  superpowers skills; this file adds only the house rules and the write-back.
- **One NEXT line** at the end of every pass, same as `/flow`. Usually it
  names the loop stage to resume, not another pass — passes de-risk the loop;
  they aren't a second loop.
- Voice: terse analyst register, no emoji in output, match `/flow`.

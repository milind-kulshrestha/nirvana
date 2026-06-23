---
name: analyzing-human-logs
description: >
  Turn the user's hand-written Nirvana Issue Log (terse Obsidian shorthand) into
  well-formed GitHub issues. Use when asked to "go through the issue log", "file
  issues from my notes", "triage the issue log", process a bullet from the
  Obsidian Issue Log, or convert a jotted idea/bug/feature note into a GitHub
  issue/feature request. Grills the user to flesh out each terse line before
  filing. Nirvana-specific: reads the Obsidian "Issue Log.md".
---

# Analyzing human logs

The user keeps a freeform log of bugs/features at
`/Users/mk/Library/Mobile Documents/iCloud~md~obsidian/Documents/Mobile Cloud/Projects/Nirvana/Issue Log.md`.
Each bullet is **terse shorthand** — half a thought, no repro steps, no acceptance
criteria. This skill turns those lines into well-formed GitHub issues in
`milind-kulshrestha/nirvana`, but only after interrogating the user enough to
write something an engineer could actually act on.

**Core rule: never file an issue straight from a log line.** The bullets are
shorthand the user wrote for themselves; they are *inputs to a conversation*, not
issue bodies. Grill first, draft second, confirm third, file last. Copy-pasting a
bullet into `gh issue create` is the failure mode this skill exists to prevent.

## Two modes

Decided by the argument:

- **Triage mode** (no argument) — read the whole log, list every open candidate
  bullet, and let the user pick which one(s) to work. Then process each chosen one
  through the focused workflow.
- **Focused mode** (`/analyzing-human-logs <selector or description>`) — the
  argument points at one item (a quote/keyword from a bullet, or a fresh
  description). Match it to a log line if possible, then run the focused workflow
  on that single item.

**In focused mode, confirm the match before grilling.** Echo which bullet you
matched (verbatim) and that you're treating it as a single item — e.g. `Matched:
"port. acct filter fuzzy" → one issue. Right one?`. If the selector matches
several bullets, or none (a fresh idea), say so and confirm the interpretation
before spending the user's time on the interview. This prevents grilling the
wrong line.

## 1. Read the log (mandatory first step)

```bash
cat "/Users/mk/Library/Mobile Documents/iCloud~md~obsidian/Documents/Mobile Cloud/Projects/Nirvana/Issue Log.md"
```

Treat it as **read-only** for now (writeback only happens in step 6, on
confirmation). Split it into individual candidate items — one bullet = one
candidate, even when a bullet crams several thoughts together (those usually need
splitting into multiple issues; flag that to the user). If the file is empty or
missing, stop and say so.

In triage mode, present the parsed list (numbered, verbatim) and ask which to work.
Do not start grilling all of them at once.

## 2. Grill relentlessly (the heart of this skill)

For the chosen item, interrogate the user until you could write the issue without
guessing. Ask in small batches, not one giant wall. Keep going until the unknowns
that matter are closed — *relentless* means you don't settle for the first vague
answer.

Cover, as relevant to whether it's a bug or a feature:

- **What exactly** — restate the bullet in full sentences; confirm you read it
  right (shorthand is easy to misread).
- **Type & scope** — bug, feature, chore, or several issues hiding in one line?
- **Bug specifics** — repro steps, what happened vs. expected, where in the UI/API,
  how often, any error text or screenshot.
- **Feature specifics** — the user problem behind it, who hits it, the smallest
  version worth shipping, what's explicitly out of scope.
- **Acceptance criteria** — how we'll know it's done (concrete, checkable).
- **Priority / severity** — and why now.

Ground every claim about *current* behavior in the codebase, not the bullet: open
the relevant file and cite `path:line` (e.g. confirm a "delete button not working"
against the actual handler in `frontend/src/...`). If the bullet references a
known area, read it before asking the user things the code already answers.

When the user's answers conflict with what the code shows, surface that — don't
paper over it.

## 3. Draft the issue(s)

Write a real issue body from the grilling. The body is a REQUIRED schema —
every section below must be present (mirrors how #28 is structured):

- **Title** — specific and action-oriented (not the raw bullet).
- **Body** — these named sections, all required:
  - A problem/symptom statement (and repro/expected-vs-actual *or* feature
    rationale).
  - A `## Root cause (path:line)` section with at least one `path:line`
    citation grounding current behavior. This is non-optional: if grilling
    could not produce a `path:line`, grounding is incomplete — go back and
    ground it (open the code, cite the line), do not file.
  - A `## Acceptance criteria` checklist of `- [ ]` items that are concrete
    and checkable. An issue without an acceptance checklist is not ready to
    file.
- **Label** — a sensible one (`bug`, `enhancement`, `agent`, …).
- If the bullet was really N issues, draft N separate issues and say so.

## 4. Check existing issues, then propose — and STOP for confirmation

Before drafting is final, list current issues to avoid duplicates:

```bash
gh issue list --repo milind-kulshrestha/nirvana --state open --limit 100
```

If a close match exists, propose commenting on / updating it instead of opening a
duplicate. Then present the drafted issue(s) to the user — full title, body, label
— and **stop and wait for explicit approval.** Filing GitHub issues is
outward-facing and not cleanly reversible; create them only after the user says go.

## 5. File only what was approved

```bash
gh issue create --repo milind-kulshrestha/nirvana \
  --title "…" --body "…" --label "…"
```

File exactly the approved set — no extras, no "while I'm here" additions. Capture
each new issue's URL/number for the next step.

## 6. Offer to mark the item filed in the log

After filing, **offer** to annotate the handled bullet in `Issue Log.md` — and
wait for a yes before editing. The log is the user's Obsidian note; edit it
surgically:

- Default annotation: append the filed issue number/URL to the bullet, e.g.
  ` ✅ #123` — or strike it through if the user prefers, or remove it. Ask which.
- Use `Edit` with the exact bullet text as `old_string`; change only that line.
  Never rewrite, reformat, or reorder the rest of the file.

If the user declined log writeback for this session, skip silently.

## Red flags — STOP

- About to `gh issue create` from a bullet without grilling → stop; the bullet is
  an input, not an issue body.
- About to file before showing the draft and getting a yes → propose-then-confirm.
- Skipping `gh issue list` → you'll create duplicates.
- Asserting current app behavior from the bullet alone → open the code, cite
  `path:line`.
- One cramped bullet filed as one vague issue → split it into the real issues.
- Filing an issue with no `## Acceptance criteria` checklist, or with no
  `path:line` grounding the current behavior → stop; the build/review/ship
  stages downstream depend on both.
- Editing `Issue Log.md` before filing, or without the user's ok → writeback is
  step 6 and confirmation-gated; only ever touch the one handled line.

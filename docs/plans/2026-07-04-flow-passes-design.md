# `/pass` — optional de-risking passes for the `/flow` loop

**Date:** 2026-07-04 · **Status:** approved · **Branch:** `feat/flow-passes`

## Problem

The `/flow` loop (intake → grill → filed → building → review → ship) moves one
item through with human gates, but it has no vocabulary for the *unknowns*
work: finding your blind spots before touching unfamiliar code, prototyping
when criteria are "know it when I see it", logging mid-implementation
deviations, or verifying you actually understand a change before merging it.
Those techniques (blind-spot pass, interview, references, implementation
notes, quiz, pitch) exist as ad-hoc prompting habits; nothing in the loop
surfaces or records them.

## Decisions (settled in brainstorm)

1. **Scope: the full arc** — all eight techniques, not just blind-spot.
2. **Structure: optional passes only.** The rail stays exactly six stages; no
   new stages, no new gates. Each stage *advertises* the passes that fit it.
3. **Packaging: one `/pass` dispatcher** (`.claude/commands/pass.md`).
   Net-new techniques live inline; `prototype` and `plan` delegate to
   `superpowers:brainstorming` / `superpowers:writing-plans` and only add
   state write-back — conductor, not orchestra, same as `/flow`.
4. **State: track passes + artifacts.** `.nirvana-flow.json` gains a `passes`
   map (`{name: {at, artifact, result?}}`) so the ledger survives `/clear`.
5. **Artifacts: split durable vs scratch.** Plans → `docs/plans/` (committed,
   existing convention). Notes, quiz reports, pitch drafts →
   `.flow-passes/<issue>/` (git-ignored) so they never dirty the PR diff.
6. **Gating: soft-gate warnings only**, matching the existing warn-once idiom:
   `/flow build` warns if neither `blindspot` nor `plan` ran; `/flow ship` and
   `/ship` warn if no quiz with `result:"passed"`. Never block.

## The roster

| Pass | Fits stage | Implementation | Artifact |
|------|-----------|----------------|----------|
| `blindspot` | grill, filed, building | inline | none (state only) |
| `interview` | grill, filed | inline | none |
| `prototype` | grill, filed | delegates to `superpowers:brainstorming` | throwaway HTML mock (scratch) |
| `references` | filed, building | inline | none |
| `plan` | filed | delegates to `superpowers:writing-plans` | `docs/plans/…` (committed) |
| `notes` | building | inline | `.flow-passes/<issue>/implementation-notes.md` |
| `quiz` | review, ship | inline | `.flow-passes/<issue>/quiz.html` + `result` |
| `pitch` | ship, done | inline | `.flow-passes/<issue>/pitch.md` |

"Fits stage" is advisory; any pass can run at any time.

### Pass behaviors (net-new)

- **`blindspot`** — asks two anchoring questions (what are you about to do;
  what do you already know about this area), then does the research itself:
  `.codesight/` maps, module docs, git history of the touched files, related
  closed issues/PRs. Output: (1) unknown unknowns ranked by likelihood of
  biting, grounded in `path:line`; (2) potholes — repo invariants (envelope
  wrapping, dual-mode, permission pipeline); (3) historical context — prior
  attempts, reverts, adjacent issues; (4) 3–5 better prompts the user could
  now write.
- **`interview`** — inverse of the grill: one question at a time, prioritizing
  answers that would change the architecture; stops when remaining unknowns
  are cosmetic; ends restating decisions as a confirmable numbered list.
- **`references`** — user points at source (repo folder, vendored lib, URL,
  another module); extract the semantics worth copying — behavior, edge
  cases, interfaces — and state them as requirements for the current item.
- **`notes`** — create/append `implementation-notes.md` with `Decisions` /
  `Deviations` / `Edge cases found`; standing instruction: on deviation from
  plan, pick the conservative option, log it, keep going. Append-only.
- **`quiz`** — HTML report of the change (context, intuition, what/why) with
  a quiz at the bottom; user answers in chat; honest grading; `result`
  recorded in state; `/ship` soft-gates on it.
- **`pitch`** — package issue + plan + notes + diff into one shareable
  demo-first doc.

## State schema addition

```jsonc
"passes": {
  "blindspot": { "at": "2026-07-04T18:20:00Z", "artifact": null },
  "plan":      { "at": "…", "artifact": "docs/plans/2026-07-04-x.md" },
  "quiz":      { "at": "…", "artifact": ".flow-passes/108/quiz.html", "result": "passed" }
}
```

Only `quiz` carries `result`. `/flow done` resets the map with the rest of the
item state and offers to delete `.flow-passes/<issue>/`.

## File changes

1. **New:** `.claude/commands/pass.md` — the dispatcher.
2. **Edit:** `.claude/commands/flow.md` — schema block gains `passes`; orient
   prints a one-line pass ledger when non-empty; each stage section gains one
   advisory pass line; two soft gates (build, ship); done resets passes.
3. **Edit:** `.claude/commands/ship.md` — Step 0 also surfaces the quiz
   status; warn-once if absent/failed.
4. **Edit:** `.gitignore` — add `.flow-passes/`.

## Verification

Markdown workflow files — no pytest surface. Verify by dry read-through of
each `/pass` dispatch path and a live smoke of `/pass` orient against a
populated `.nirvana-flow.json`.

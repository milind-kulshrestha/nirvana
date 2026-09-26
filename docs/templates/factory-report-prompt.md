# Report prompt — `/factory` reports

`/factory` produces three report kinds across an epic's life, all from one
template family and one delivery channel. This file is the instruction set for
what each report covers; the shared skeleton, section sets, and publish flow live
in [`report/`](report/):

- [`report/skeleton.html`](report/skeleton.html) — the one HTML template (fill by hand; no renderer).
- [`report/README.md`](report/README.md) — the three kinds + required sections.
- [`report/PUBLISHING.md`](report/PUBLISHING.md) — the gh-pages publish flow.

Edit this file to change what a report covers or how it reads, then tell me
"regenerate the <kind> report". Delivery is gh-pages
(`https://milind-kulshrestha.github.io/nirvana/<report>.html`); email is dead
(`scripts/now_what.py send` is a disabled no-op).

## The three kinds

| Kind | When | The one job |
|------|------|-------------|
| **design** | before building, once the brief is locked | the gate — decisions + recommendations the user approves or redirects |
| **status** | mid-drain | burndown — PRs open, blocked stories, red tests |
| **ship** | after the drain merges | what merged, what closed, review cost |

Section sets per kind are in [`report/README.md`](report/README.md). Everything
below is the extra depth the **design** report carries (it's the richest — it
has to earn the build).

## design report — sections

1. **What it is & where it sits** — /factory vs /flow vs /loop, one-line each.
2. **The line** — the four phases with which are gated vs autonomous.
3. **Phase 1 vision-lock grill** — inputs read, what I grill on, the locked brief.
4. **Phase 2 test-case design** — domain/business-logic emphasis, worked example,
   and the gate-timing decision (D1).
5. **Phase 3 swarm drain** — dispatch model + the full agent build brief.
6. **State & command surface** — `.nirvana-factory.json` schema + subcommands.
7. **Known risks & open decisions** — worktree-isolation risk (R1) + D-series.
8. **Build plan** — the concrete files I'll create/change.
9. **Code impact** — descriptive table of every file touched with its classes,
   methods, decorators, and API routes, written for human understanding. Mark
   NEW vs MODIFIED. Be explicit where a category is empty (e.g. no API routes —
   /factory is tooling, not a backend feature).
10. **Data schema** — the `.nirvana-factory.json` manifest as a field-by-field
    spec (field, type, meaning) for `FactoryState` / `StoryItem` / `TestCase` /
    `FactoryBrief`. D7 resolved to **raw JSON** (LLM-written, read defensively by
    the hook — matches /flow & /loop); Pydantic was dropped because the writer is
    the LLM, so a model can't constrain it. Revisit only if real Python
    reads/writes the manifest or the shapes are shared with backend app code.

## Rules for the content (all kinds)

- Self-contained HTML from `report/skeleton.html`. No external assets, no
  network. Dark analyst theme, amber `#f59e0b` accent, mono for code/state,
  terse voice, no emoji.
- Ground claims in real repo paths (`docs/plans/...`, memory files, existing
  `/flow` + `/loop` specs). No invented file paths.
- Every genuinely open choice in a design report is a numbered **DECISION** block
  with my recommended default — feedback resolves it, so I never stall on it.
- Carry forward locked context: vision is already set
  (`docs/plans/2026-07-06-vision-and-brand.md`), so the grill is *alignment*, not
  re-derivation. /factory is a NEW command, not a change to /flow or /loop.
- Inherit the /loop worktree-isolation fix as a hard requirement
  (see memory `project_loop_worktree_isolation_broken.md`).

## Delivery

Publish per [`report/PUBLISHING.md`](report/PUBLISHING.md): gh-pages worktree →
copy HTML under a slug → commit → push → update `index.html` → curl-verify the
URL returns `200` before claiming it's live (Pages deploys lag 1-5 min). If the
push fails, report the failure — never claim a report is published without a
`200`. Feedback is the user's plain-words reply next session; for the design
report that reply is the gate verdict.

## Tunable knobs (change these, I regenerate)

- DECISION defaults (design report): D1 test-gate timing, D2 story source,
  D3 draft PRs, D4 concurrency, D5 dependencies, D6 durable brief doc,
  D7 Pydantic vs raw JSON.
- Section list per kind — see `report/README.md`; add/remove/reorder there.
- Depth: currently ~one screen per section. Say "go deeper on phase N" or
  "trim to a one-pager".

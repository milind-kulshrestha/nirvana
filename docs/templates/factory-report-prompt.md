# Report prompt — `/factory` buildout

Edit this file to change what the buildout report covers or how it reads, then
tell me "regenerate the factory report". I read this file as the instruction set
and rewrite `workspace/factory-buildout-report.html` to match.

## Output

- Single self-contained HTML file at `workspace/factory-buildout-report.html`
  (no external assets, no network).
- House style from `workspace/scheduled-workflows-explainer.html`: dark analyst
  theme, amber `#f59e0b` accent, mono for code/state, terse voice, no emoji.
- Every section carries a **feedback textarea** that autosaves to `localStorage`.
  A sticky toolbar exposes: copy-feedback-as-markdown, download `.md`, clear.
  The markdown export is what the user hands back to me to drive the build.

## What the report must cover (sections)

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

## Rules for the content

- Ground claims in real repo paths (`docs/plans/...`, memory files, existing
  `/flow` + `/loop` specs). No invented file paths.
- Every genuinely open choice is a numbered **DECISION** block with my
  recommended default in green — feedback resolves it, so I never stall on it.
- Carry forward locked context: vision is already set
  (`docs/plans/2026-07-06-vision-and-brand.md`), so the grill is *alignment*, not
  re-derivation. /factory is a NEW command, not a change to /flow or /loop.
- Inherit the /loop worktree-isolation fix as a hard requirement
  (see memory `project_loop_worktree_isolation_broken.md`).

## Tunable knobs (change these, I regenerate)

- DECISION defaults (D1 test-gate timing, D2 story source, D3 draft PRs,
  D4 concurrency, D5 dependencies, D6 durable brief doc, D7 Pydantic vs raw JSON).
- Section list above — add/remove/reorder.
- Depth: currently ~one screen per section. Say "go deeper on phase N" or
  "trim to a one-pager".

---
name: nirvana-frontend-design
description: Use when building or modifying any Nirvana UI — components, pages, tables, styling, motion, number display. Encodes the current design law (semantic tokens, amber accent, motion policy, shared formatters) and which parts of DESIGN_GUIDE.md are superseded.
---

# Nirvana Frontend Design Sensibilities

Philosophy lives in `docs/design/DESIGN_GUIDE.md` (restraint, whitespace,
function-first — still canonical). The implementation law below postdates that
guide's code examples and wins on conflict.

## The law (epic #110, shipped July 2026)

1. **Semantic tokens only.** `bg-background`, `bg-card`, `text-foreground`,
   `text-muted-foreground`, `border-border`, `text-primary`, `text-success`,
   `text-destructive`. No hex, no `gray-*`/`neutral-*`/`blue-*` literals.
   Canvas/SVG libs that need concrete colors resolve CSS vars at render time.
2. **Accent is Bloomberg-amber** (`primary`, `#f59e0b`) with **dark ink on
   top** — white text vibrates on amber. One accent per view.
3. **Selected state is one token**: `selectedClasses` from
   `frontend/src/lib/selectedState.js` (`bg-primary/10 text-primary`, no
   border; radius and weight come from the component's own shape). Never
   invent a new active-state treatment.
4. **Numbers go through `frontend/src/lib/format.js`**: `fmtCurrency` (cents
   below $100k, whole dollars above), `fmtCompact` (dense table cells),
   `fmtPct`, `fmtDelta` (▲/▼ so gain/loss survives without color). Nil → `—`.
   Never hand-roll money/percent formatting in a page.
5. **Motion policy: nothing moves unless the user moved it.** No entrance
   animations, no stagger, no auto-scroll (canvas follows the stream only when
   the user is pinned to bottom; otherwise show "Jump to latest").
   User-initiated changes may ease 120–180 ms. Content updating in place never
   unmounts, blanks to a spinner, or shoves the layout — keep the previous
   view mounted and dimmed while fetching. Respect `prefers-reduced-motion`.
6. **Page chrome is shared**: use PageHeader and the shared page container —
   don't hand-roll page titles or page padding.
7. **Density**: flat blocks over nested cards inside tables; calm compose bar;
   destructive actions get an explicit confirm, never a bare click-to-delete.

## Also

- shadcn/ui components first (see the shadcn-ui skill); path alias `@/` =
  `frontend/src/`.
- **Restyle ≠ remove.** If a visual change would drop or degrade a capability,
  STOP and list what would be lost before proceeding (hard rule).
- Tests: Vitest + happy-dom, colocated `*.test.js(x)` next to the source.

## Superseded in DESIGN_GUIDE.md

Raw `blue-600`/`neutral-*` class examples (pre-token-system), the entrance
animation + stagger patterns (violate the motion policy), and "Blue: our
primary" (amber now). When the guide's code disagrees with the law above, the
law wins.

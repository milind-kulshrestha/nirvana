# Block-kind binding-slot spec (Issue #25)

## Problem

"Where bindings live within a block" is encoded independently in four places with
nothing forcing them to agree:

1. `backend/app/lib/files/views.py` `_validate_block` — per-kind `if/elif`.
2. `backend/app/lib/files/views.py` `collect_bindings` — backend collector (dead in prod; tests + future scheduler).
3. `frontend/src/components/blocks/viewBindings.js` `collectBlockBindings` / `alignResolved`.
4. `frontend/src/components/ResearchPanel.jsx` — a fourth hand-rolled copy over `doc.metrics`.

Adding a bound block kind, or a second slot to an existing kind, means editing 4–5 spots
that drift silently (a kind that validates + renders but is missing from a collector shows
perpetual "loading" with no error).

## Decisions

- **Separate per-language specs** (not a shared JSON manifest). One JS table co-located with
  `blockRegistry.js`; one Python mirror in `views.py`. Each single-sourced within its language;
  no cross-language build/load coupling.
- **Slot-path-list encoding.** `kind -> [slotPath]` where a path is `'block.binding'` or
  `'items[].binding'`. Generic over slot count; admits future `'series[].binding'` with no
  collector change.
- **Spec drives binding *location* only.** Kind-specific structural rules (table/chart
  binding-XOR-static, quote_card binding-required, metric_grid non-empty items, markdown content)
  stay as per-kind validation — they can't honestly be expressed as a slot list.
- **`alignResolved` generic over a single array slot.** Spec slot descriptor decides scalar
  (non-array path) vs array-aligned (array path → `items`/`series` length). Renderer prop contract
  unchanged. Multiple binding slots per block is deferred (YAGNI) with a clear extension point.

## Spec

```
metric_grid -> ['items[].binding']
table       -> ['block.binding']   # optional (XOR static columns/rows)
chart       -> ['block.binding']   # optional (XOR static series)
quote_card  -> ['block.binding']   # required
markdown, compute -> none
```

A path parses to `{ array: 'items' | null, field: 'binding' }`.

## Consumers after refactor

| Consumer | Change |
|----------|--------|
| `viewBindings.js` `collectBlockBindings` | Walk blocks; for each spec slot of the kind, emit binding + generic slot `{ blockIndex, array?, arrayIndex? }` in document order. |
| `viewBindings.js` `alignResolved` | Route envelope to scalar `out[blockIndex]` (non-array slot) or array-aligned `out[blockIndex][arrayIndex]` (array slot, length from `block[array]`). |
| `ResearchPanel.jsx` | Drop bespoke index bookkeeping; call shared collector by wrapping `[{ kind: 'metric_grid', items: metrics }]`, take `resolved[0]`. |
| `views.py` `_validate_block` | Keep structural rules; replace per-branch `_check_block_binding` for block-level slots with one spec-driven pass. metric_grid item bindings stay in shared `validate_metric_item`. |
| `views.py` `collect_bindings` | Walk the spec generically instead of the metric_grid special-case. |

## Acceptance

- New bound kind = one spec entry per language; both collectors + the binding-validation pass pick it up (structural rule still authored per kind).
- A block with an array binding slot resolves correctly (envelopes routed to the right index).
- Existing `ViewPage.test.jsx` resolved-output assertions and `test_files_views.py`
  `collect_bindings` order assertions stay green (slot *addressing* shape may change; resolved
  output + collected order must not).

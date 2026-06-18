// Single source of truth for *where bindings live* within each view block kind.
// Render lives in blockRegistry.js; binding location lives here so adding a
// bound kind (or a new slot to one) is a one-line edit that the validator and
// both collectors pick up. Backend mirror: app/lib/files/views.py
// BLOCK_BINDING_SLOTS — the two must stay in sync (separate per-language specs).
//
// A slot path is 'block.binding' (one binding on the block) or
// 'items[].binding' (one binding per element of block.items). The grammar
// admits future array slots like 'series[].binding' with no collector change.
export const BLOCK_BINDING_SLOTS = {
  metric_grid: ['items[].binding'],
  table: ['block.binding'],
  chart: ['block.binding'],
  quote_card: ['block.binding'],
  // markdown, compute: no binding slots.
};

// 'items[].binding' -> { array: 'items', field: 'binding' }
// 'block.binding'   -> { array: null,    field: 'binding' }
export function parseSlotPath(path) {
  const [head, field] = path.split('.');
  const array = head.endsWith('[]') ? head.slice(0, -2) : null;
  return { array, field };
}

// Parsed slot descriptors for a kind; empty array for unbound/unknown kinds.
export function bindingSlotsForKind(kind) {
  return (BLOCK_BINDING_SLOTS[kind] ?? []).map(parseSlotPath);
}

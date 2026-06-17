import { bindingSlotsForKind } from './blockBindings';

// Walk a view's blocks and collect every live binding with enough addressing
// to route resolved envelopes back. Slot location is driven entirely by
// blockBindings.js (BLOCK_BINDING_SLOTS), so a new bound kind needs no change
// here. A slot is `{ blockIndex }` for a block-level binding, or
// `{ blockIndex, array, arrayIndex }` for a per-element array binding.
// Bindings come back in document order: block order, then array order.
export function collectBlockBindings(blocks) {
  const bindings = [];
  const slots = [];
  (blocks ?? []).forEach((block, blockIndex) => {
    for (const slot of bindingSlotsForKind(block?.kind)) {
      if (slot.array == null) {
        if (block?.[slot.field]) {
          bindings.push(block[slot.field]);
          slots.push({ blockIndex });
        }
      } else {
        (block?.[slot.array] ?? []).forEach((item, arrayIndex) => {
          if (item?.[slot.field]) {
            bindings.push(item[slot.field]);
            slots.push({ blockIndex, array: slot.array, arrayIndex });
          }
        });
      }
    }
  });
  return { bindings, slots };
}

// Re-shape index-aligned envelopes into per-block `resolved` props: a scalar
// envelope for block-level slots, an array aligned to `block[array]` for array
// slots. Generic over which array prop carries the binding (items, future
// series, …); a block with multiple binding slots is not supported yet (YAGNI).
export function alignResolved(blocks, slots, results) {
  const out = new Array((blocks ?? []).length).fill(undefined);
  if (!results) return out;
  slots.forEach((slot, i) => {
    const envelope = results[i];
    if (slot.array == null) {
      out[slot.blockIndex] = envelope;
    } else {
      if (!Array.isArray(out[slot.blockIndex])) {
        const len = blocks[slot.blockIndex]?.[slot.array]?.length ?? 0;
        out[slot.blockIndex] = new Array(len).fill(undefined);
      }
      out[slot.blockIndex][slot.arrayIndex] = envelope;
    }
  });
  return out;
}

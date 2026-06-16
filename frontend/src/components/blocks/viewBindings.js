// Walk a view's blocks and collect every live binding with enough addressing
// to route resolved envelopes back: single-slot blocks key on blockIndex,
// metric_grid slots also carry their item index.
export function collectBlockBindings(blocks) {
  const bindings = [];
  const slots = []; // { blockIndex, itemIndex? } aligned with bindings
  (blocks ?? []).forEach((block, blockIndex) => {
    if (block?.kind === 'metric_grid') {
      (block.items ?? []).forEach((item, itemIndex) => {
        if (item?.binding) {
          bindings.push(item.binding);
          slots.push({ blockIndex, itemIndex });
        }
      });
    } else if (block?.binding) {
      bindings.push(block.binding);
      slots.push({ blockIndex });
    }
  });
  return { bindings, slots };
}

// Re-shape index-aligned envelopes into per-block `resolved` props:
// an envelope for one-slot blocks, an items-aligned array for metric_grid.
export function alignResolved(blocks, slots, results) {
  const out = new Array((blocks ?? []).length).fill(undefined);
  if (!results) return out;
  slots.forEach((slot, i) => {
    const envelope = results[i];
    if (slot.itemIndex == null) {
      out[slot.blockIndex] = envelope;
    } else {
      if (!Array.isArray(out[slot.blockIndex])) {
        out[slot.blockIndex] = new Array(
          blocks[slot.blockIndex]?.items?.length ?? 0,
        ).fill(undefined);
      }
      out[slot.blockIndex][slot.itemIndex] = envelope;
    }
  });
  return out;
}

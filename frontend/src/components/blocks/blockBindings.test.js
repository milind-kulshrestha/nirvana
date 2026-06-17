import { describe, it, expect } from 'vitest';
import {
  BLOCK_BINDING_SLOTS,
  parseSlotPath,
  bindingSlotsForKind,
} from './blockBindings';

describe('parseSlotPath', () => {
  it('parses a block-level slot', () => {
    expect(parseSlotPath('block.binding')).toEqual({ array: null, field: 'binding' });
  });

  it('parses an array slot', () => {
    expect(parseSlotPath('items[].binding')).toEqual({
      array: 'items',
      field: 'binding',
    });
  });
});

describe('bindingSlotsForKind', () => {
  it('returns parsed descriptors for a bound kind', () => {
    expect(bindingSlotsForKind('metric_grid')).toEqual([
      { array: 'items', field: 'binding' },
    ]);
    expect(bindingSlotsForKind('quote_card')).toEqual([
      { array: null, field: 'binding' },
    ]);
  });

  it('returns empty for kinds with no bindings or unknown kinds', () => {
    expect(bindingSlotsForKind('markdown')).toEqual([]);
    expect(bindingSlotsForKind('compute')).toEqual([]);
    expect(bindingSlotsForKind('mystery')).toEqual([]);
  });

  it('declares a slot for every binding-bearing kind', () => {
    expect(Object.keys(BLOCK_BINDING_SLOTS).sort()).toEqual([
      'chart',
      'metric_grid',
      'quote_card',
      'table',
    ]);
  });
});

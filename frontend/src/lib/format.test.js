import { describe, it, expect } from 'vitest';
import { fmtCurrency, fmtCompact, fmtPct, fmtDelta, fmtNumber } from './format';

// P2 (#113): one number formatter (findings 14, 15, 18).
describe('fmtCurrency', () => {
  it('shows cents below $100k', () => {
    expect(fmtCurrency(1234.5)).toBe('$1,234.50');
    expect(fmtCurrency(99999.99)).toBe('$99,999.99');
  });
  it('drops cents at/above $100k (whole dollars, comma-grouped)', () => {
    expect(fmtCurrency(482916.4271)).toBe('$482,916');
    expect(fmtCurrency(100000)).toBe('$100,000');
  });
  it('handles negatives and nullish', () => {
    expect(fmtCurrency(-1234.5)).toBe('-$1,234.50');
    expect(fmtCurrency(null)).toBe('—');
    expect(fmtCurrency(undefined)).toBe('—');
    expect(fmtCurrency(NaN)).toBe('—');
  });
});

describe('fmtCompact (dense table cells keep abbreviation)', () => {
  it('abbreviates millions and thousands', () => {
    expect(fmtCompact(1_250_000)).toBe('$1.25M');
    expect(fmtCompact(3400)).toBe('$3.4k');
    expect(fmtCompact(-3400)).toBe('-$3.4k');
    expect(fmtCompact(42.5)).toBe('$42.50');
  });
  it('handles nullish', () => {
    expect(fmtCompact(null)).toBe('—');
  });
});

describe('fmtPct', () => {
  it('formats two decimals with a percent sign', () => {
    expect(fmtPct(2.345)).toBe('2.35%');
    expect(fmtPct(-1.1)).toBe('-1.10%');
  });
  it('optionally prepends + for positives', () => {
    expect(fmtPct(2.3, { signed: true })).toBe('+2.30%');
    expect(fmtPct(-2.3, { signed: true })).toBe('-2.30%');
  });
  it('handles nullish', () => {
    expect(fmtPct(null)).toBe('—');
  });
});

describe('fmtDelta (direction survives without color)', () => {
  it('prefixes ▲ for gains and ▼ for losses on the absolute magnitude', () => {
    expect(fmtDelta(2.34, (v) => `${v.toFixed(2)}%`)).toBe('▲ 2.34%');
    expect(fmtDelta(-2.34, (v) => `${v.toFixed(2)}%`)).toBe('▼ 2.34%');
  });
  it('defaults to a 2-decimal magnitude', () => {
    expect(fmtDelta(5)).toBe('▲ 5.00');
  });
  it('zero carries no arrow', () => {
    expect(fmtDelta(0, (v) => `${v.toFixed(2)}%`)).toBe('0.00%');
  });
  it('handles nullish', () => {
    expect(fmtDelta(null)).toBe('—');
  });
});

describe('fmtNumber (plain grouped number, no currency)', () => {
  it('groups thousands at 2 decimals', () => {
    expect(fmtNumber(5712.5)).toBe('5,712.50');
  });
  it('handles nullish', () => {
    expect(fmtNumber(undefined)).toBe('—');
  });
});

import { describe, it, expect } from 'vitest';
import { formatValue, formatFixed } from './formatNumber';

describe('formatValue', () => {
  it('renders an em-dash for null/undefined', () => {
    expect(formatValue(null)).toBe('—');
    expect(formatValue(undefined)).toBe('—');
  });

  it('renders integers with thousands grouping, no decimals', () => {
    expect(formatValue(1000)).toBe((1000).toLocaleString());
  });

  it('renders non-integers with up to 2 fraction digits', () => {
    expect(formatValue(31.2)).toBe(
      (31.2).toLocaleString(undefined, { maximumFractionDigits: 2 }),
    );
  });

  it('stringifies objects and passes strings through', () => {
    expect(formatValue({ a: 1 })).toBe('{"a":1}');
    expect(formatValue('46.6%')).toBe('46.6%');
  });
});

describe('formatFixed', () => {
  it('renders an em-dash for null and NaN', () => {
    expect(formatFixed(null)).toBe('—');
    expect(formatFixed(NaN)).toBe('—');
  });

  it('formats with fixed precision (default 2 digits)', () => {
    expect(formatFixed(250)).toBe(
      (250).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }),
    );
  });

  it('honors a custom digit count', () => {
    expect(formatFixed(1.23456, 3)).toBe(
      (1.23456).toLocaleString(undefined, {
        minimumFractionDigits: 3,
        maximumFractionDigits: 3,
      }),
    );
  });
});

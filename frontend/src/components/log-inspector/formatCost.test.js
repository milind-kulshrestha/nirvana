import { describe, it, expect } from 'vitest';
import { formatCost } from './formatCost';

describe('formatCost', () => {
  it('formats a numeric cost with the default precision', () => {
    expect(formatCost(0.12345)).toBe('$0.1235');
  });

  it('honors a custom precision', () => {
    expect(formatCost(0.12345, 3)).toBe('$0.123');
  });

  it('renders the em-dash fallback for falsy/zero cost', () => {
    expect(formatCost(0)).toBe('—');
    expect(formatCost(null)).toBe('—');
    expect(formatCost(undefined)).toBe('—');
  });

  it('renders the sub-cent label for tiny costs', () => {
    expect(formatCost(0.0005)).toBe('<$0.001');
  });

  // Regression: a truthy non-numeric cost (e.g. a stringified MagicMock that
  // leaked into ~/.nirvana/logs/*.jsonl) must not throw `cost.toFixed is not a
  // function` — it should degrade to the fallback. See issue #47.
  it('does not throw on a non-numeric cost string', () => {
    expect(() =>
      formatCost("<MagicMock name='mock._hidden_params.get()' id='5214117840'>"),
    ).not.toThrow();
    expect(
      formatCost("<MagicMock name='mock._hidden_params.get()' id='5214117840'>"),
    ).toBe('—');
  });

  it('coerces a numeric string to a number', () => {
    expect(formatCost('0.5')).toBe('$0.5000');
  });

  it('renders the fallback for NaN', () => {
    expect(formatCost(NaN)).toBe('—');
  });
});

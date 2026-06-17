// Shared value formatting for the view-block and canvas-artifact renderers, so
// the same value renders identically in a table, a metric grid, and a quote
// card (GH #26). One place to evolve currency / thousands / dash rules.

// Integer-or-2-decimal locale formatting; objects → JSON, null/undefined → em-dash.
export function formatValue(value) {
  if (value == null) return '—';
  if (typeof value === 'number') {
    return Number.isInteger(value)
      ? value.toLocaleString()
      : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

// Fixed-precision locale formatting (quote cards). NaN/null/undefined → em-dash.
export function formatFixed(value, digits = 2) {
  if (value == null || Number.isNaN(value)) return '—';
  return Number(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

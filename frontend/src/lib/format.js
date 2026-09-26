// One number formatter for the app (#113). Pages must not hand-roll money/pct
// formatting — route through here so cents/grouping/arrows stay consistent.

const DASH = '—';
const isNil = (n) => n == null || Number.isNaN(n);

// Money with thousands separators — cents below $100k, whole dollars at/above
// (per design spec: $482,916, not $482,916.43). No leading + on positives.
export function fmtCurrency(n) {
  if (isNil(n)) return DASH;
  const digits = Math.abs(n) >= 100_000 ? 0 : 2;
  return n.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

// Compact money for dense table cells ($1.25M, $3.4k). Kept separate from
// fmtCurrency so summary cards read full numbers while narrow columns stay
// legible. ponytail: two formatters, not one with a mode flag — the call sites
// want different defaults, not a toggle.
export function fmtCompact(n) {
  if (isNil(n)) return DASH;
  const abs = Math.abs(n);
  const sign = n < 0 ? '-' : '';
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1)}k`;
  return `${sign}$${abs.toFixed(2)}`;
}

// Percent to two decimals. `signed` prepends + for positives (− stays via toFixed).
export function fmtPct(n, { signed = false } = {}) {
  if (isNil(n)) return DASH;
  const plus = signed && n > 0 ? '+' : '';
  return `${plus}${n.toFixed(2)}%`;
}

// Signed change with a ▲/▼ glyph so gain/loss survives without relying on color.
// `render` formats the absolute magnitude (default: 2-decimal number).
const ARROW_UP = '▲';
const ARROW_DOWN = '▼';
export function fmtDelta(n, render = (v) => v.toFixed(2)) {
  if (isNil(n)) return DASH;
  if (n === 0) return render(0);
  const arrow = n > 0 ? ARROW_UP : ARROW_DOWN;
  return `${arrow} ${render(Math.abs(n))}`;
}

// Plain grouped number for non-dollar levels (index points, VIX) — 2 decimals.
export function fmtNumber(n) {
  if (isNil(n)) return DASH;
  return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

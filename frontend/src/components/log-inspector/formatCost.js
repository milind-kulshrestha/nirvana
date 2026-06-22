/**
 * Format a USD cost for display in the log inspector.
 *
 * Logged costs may be non-numeric — a stringified `MagicMock` can leak into
 * `~/.nirvana/logs/*.jsonl` when a test drives the harness with a mocked LLM
 * client (issue #47). Coerce defensively so a bad value degrades to the `—`
 * fallback instead of throwing `cost.toFixed is not a function`.
 *
 * @param {unknown} cost - raw cost value (number, numeric string, or garbage)
 * @param {number} [digits=4] - decimal precision
 * @returns {string} formatted cost, or `—` when not a usable number
 */
export function formatCost(cost, digits = 4) {
  const n = typeof cost === 'number' ? cost : Number(cost);
  if (!n || Number.isNaN(n)) return '—';
  if (n < 0.001) return '<$0.001';
  return `$${n.toFixed(digits)}`;
}

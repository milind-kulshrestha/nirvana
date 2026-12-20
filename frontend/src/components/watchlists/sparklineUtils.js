/**
 * Generate a deterministic intraday-style sparkline seeded by symbol + day move
 * when intraday ticks aren't fetched yet.
 */
export function generateSparkline(symbol, changePct) {
  let seed = 0;
  for (let i = 0; i < symbol.length; i++) seed = (seed * 31 + symbol.charCodeAt(i)) | 0;
  seed = Math.abs(seed) || 1;
  const rng = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
  const n = 26;
  const drift = ((changePct || 0) / 100) * 1.6;
  let v = 0.5;
  const pts = [];
  for (let i = 0; i < n; i++) {
    v += (rng() - 0.5) * 0.14 + drift / n;
    pts.push(v);
  }
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const span = max - min || 1;
  return pts.map((p) => (p - min) / span);
}

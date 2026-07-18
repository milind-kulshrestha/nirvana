// Tiny, dependency-free cron helpers for the Workflows dashboard.
// Scope: the 5-field cron shapes an agent writes for a scheduled view pass
// (fixed minute/hour, optional day-of-week or day-of-month). Anything richer
// (ranges, steps, lists) falls back to showing the raw expression rather than
// lying about it — no cron lib is worth pulling in for read-only display.
// ponytail: pattern-match the common shapes, raw fallback for the rest; swap in
// a cron parser only if workflows start using step/range/list expressions.

const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

// Parse "min hour dom mon dow" into fields, or null if it isn't 5 plain tokens.
function parse(cron) {
  if (typeof cron !== 'string') return null;
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [min, hour, dom, mon, dow] = parts;
  return { min, hour, dom, mon, dow };
}

function timeLabel(hour, min) {
  const h = Number(hour);
  const m = Number(min);
  if (!Number.isInteger(h) || !Number.isInteger(m)) return null;
  const hh = String(h).padStart(2, '0');
  const mm = String(m).padStart(2, '0');
  return `${hh}:${mm}`;
}

// "0 6 * * 1" -> "Mondays at 06:00"; "*/15 * * * *" -> "every 15 min"; unknown
// shapes echo the raw cron. Nil -> "manual".
export function humanizeCron(cron) {
  if (!cron) return 'manual';
  const f = parse(cron);
  if (!f) return cron;

  // step-minute: "*/15 * * * *"
  const stepMin = /^\*\/(\d+)$/.exec(f.min);
  if (stepMin && f.hour === '*' && f.dom === '*' && f.mon === '*' && f.dow === '*') {
    return `every ${stepMin[1]} min`;
  }

  const time = timeLabel(f.hour, f.min);
  if (!time) return cron;

  // weekly: fixed dow
  if (f.dow !== '*' && f.dom === '*') {
    const d = DAYS[Number(f.dow) % 7];
    if (d) return `${d}s at ${time}`;
  }
  // monthly: fixed day-of-month
  if (f.dom !== '*' && f.dow === '*' && Number.isInteger(Number(f.dom))) {
    return `day ${Number(f.dom)} at ${time}`;
  }
  // daily
  if (f.dom === '*' && f.dow === '*') {
    return `daily at ${time}`;
  }
  return cron;
}

// Next fire time for the common shapes, as a short local string; "—" when we
// can't compute it (unknown shape) so the row degrades cleanly.
export function nextCronRun(cron, now = new Date()) {
  const f = parse(cron);
  if (!f) return '—';
  const m = Number(f.min);
  const h = Number(f.hour);

  // step-minute: next multiple of the step from now.
  const stepMin = /^\*\/(\d+)$/.exec(f.min);
  if (stepMin && f.hour === '*') {
    const step = Number(stepMin[1]);
    if (!step) return '—';
    const next = new Date(now);
    next.setSeconds(0, 0);
    next.setMinutes(Math.floor(now.getMinutes() / step) * step + step);
    return next.toLocaleString();
  }

  if (!Number.isInteger(m) || !Number.isInteger(h)) return '—';

  const next = new Date(now);
  next.setSeconds(0, 0);
  next.setHours(h, m);

  if (f.dow !== '*' && f.dom === '*') {
    const targetDow = Number(f.dow) % 7;
    if (!Number.isInteger(targetDow)) return '—';
    let add = (targetDow - next.getDay() + 7) % 7;
    if (add === 0 && next <= now) add = 7;
    next.setDate(next.getDate() + add);
    return next.toLocaleString();
  }

  if (f.dom !== '*' && f.dow === '*' && Number.isInteger(Number(f.dom))) {
    next.setDate(Number(f.dom));
    if (next <= now) next.setMonth(next.getMonth() + 1);
    return next.toLocaleString();
  }

  // daily (or fall-through with fixed time): today if still ahead, else tomorrow.
  if (f.dom === '*' && f.dow === '*') {
    if (next <= now) next.setDate(next.getDate() + 1);
    return next.toLocaleString();
  }
  return '—';
}

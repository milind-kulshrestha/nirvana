// Tiny cron → human-readable summary for the Automation panel (#157).
// Covers the shapes view workflows actually use (fixed minute+hour, optional
// day-of-week range/list). Anything it can't parse falls back to the raw cron
// string so the user always sees *something* truthful.
// ponytail: not a full cron parser — add month/day-of-month if a workflow ever
// needs them; today they don't.

const DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

function timeOfDay(min, hour) {
  const h = Number(hour);
  const m = Number(min);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  const period = h < 12 ? 'AM' : 'PM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${period}`;
}

function daysLabel(dow) {
  if (dow === '*') return 'Every day';
  if (dow === '1-5') return 'Weekdays';
  if (dow === '0,6' || dow === '6,0') return 'Weekends';
  // explicit list or single day: "0"/"1,3,5"
  const nums = dow.split(',').map((n) => Number(n.trim()));
  if (nums.some((n) => Number.isNaN(n) || n < 0 || n > 6)) return null;
  return nums.map((n) => `${DOW[n]}s`).join(', ');
}

// e.g. "0 22 * * 1-5" → "Weekdays at 10:00 PM"
export function humanizeCron(expr) {
  if (typeof expr !== 'string' || !expr.trim()) return null;
  const parts = expr.trim().split(/\s+/);
  if (parts.length !== 5) return expr;
  const [min, hour, dom, mon, dow] = parts;
  const time = timeOfDay(min, hour);
  // Only handle the "at a specific time" family; anything with wildcards or
  // ranges in minute/hour or a constrained day-of-month/month → raw string.
  if (!time || dom !== '*' || mon !== '*') return expr;
  const days = daysLabel(dow);
  if (!days) return expr;
  return `${days} at ${time}`;
}

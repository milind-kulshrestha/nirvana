// Pure helpers for the calendar dashboard — event styling, grouping, filtering,
// and grid math. Kept framework-free so they're unit-testable in isolation.
//
// Colors resolve from shadcn semantic tokens only (no hex/gray), per the
// CLAUDE.md theme rule. Each entry is a self-contained pill class set.

export const EVENT_TYPE_OPTIONS = [
  { value: 'macro', label: 'Macro' },
  { value: 'earnings', label: 'Earnings' },
  { value: 'dividend', label: 'Dividend' },
  { value: 'ipo', label: 'IPO' },
  { value: 'split', label: 'Split' },
];

// Pill class sets, all built from semantic tokens. Macro splits on importance:
// a high-importance release (CPI, FOMC) reads as destructive/alert; routine
// releases read as warning.
const PILL = {
  macroHigh: 'bg-destructive/10 text-destructive border-destructive/20',
  macro: 'bg-warning/10 text-warning border-warning/20',
  earnings: 'bg-primary/10 text-primary border-primary/20',
  dividend: 'bg-success/10 text-success border-success/20',
  ipo: 'bg-warning/10 text-warning border-warning/20',
  split: 'bg-muted text-muted-foreground border-border',
};

/** Resolve the pill class string for an event from its type + importance. */
export function eventColorClass(event) {
  switch (event.type) {
    case 'earnings':
      return PILL.earnings;
    case 'dividend':
      return PILL.dividend;
    case 'macro':
      return event.importance === 'high' ? PILL.macroHigh : PILL.macro;
    case 'ipo':
      return PILL.ipo;
    case 'split':
      return PILL.split;
    default:
      return PILL.split;
  }
}

/** Bucket events into an object keyed by ISO date, preserving encounter order. */
export function groupByDate(events) {
  const out = {};
  for (const e of events) {
    (out[e.date] ??= []).push(e);
  }
  return out;
}

/**
 * Client-side filter for instant toggles (the API also filters server-side).
 * `types` empty ⇒ all types pass. `ticker` non-empty ⇒ case-insensitive
 * substring match on the event ticker; tickerless events (macro) are dropped.
 */
export function filterEvents(events, { types = [], ticker = '' } = {}) {
  const typeSet = new Set(types);
  const needle = ticker.trim().toLowerCase();
  return events.filter((e) => {
    if (typeSet.size && !typeSet.has(e.type)) return false;
    if (needle) {
      if (!e.ticker) return false;
      if (!e.ticker.toLowerCase().includes(needle)) return false;
    }
    return true;
  });
}

const pad = (n) => String(n).padStart(2, '0');

/** Local-time ISO date (YYYY-MM-DD) — avoids the UTC shift of toISOString(). */
export function isoDate(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function cell(date, monthIndex) {
  return {
    date,
    iso: isoDate(date),
    inMonth: date.getMonth() === monthIndex,
  };
}

/**
 * Calendar grid for `year`/`monthIndex` (0-indexed month) as flat day cells,
 * padded with leading/trailing days from adjacent months so the length is a
 * multiple of 7 (full weeks, Sunday-first).
 */
export function monthMatrix(year, monthIndex) {
  const first = new Date(year, monthIndex, 1);
  const start = new Date(year, monthIndex, 1 - first.getDay()); // back up to Sunday
  const cells = [];
  const cursor = new Date(start);
  // Always emit whole weeks until we've passed the last day of the month.
  do {
    for (let i = 0; i < 7; i++) {
      cells.push(cell(new Date(cursor), monthIndex));
      cursor.setDate(cursor.getDate() + 1);
    }
  } while (cursor.getMonth() === monthIndex || cells.length < 7);
  return cells;
}

/** The 7 day cells (Sunday-first) of the week containing `date`. */
export function weekDays(date) {
  const start = new Date(date);
  start.setDate(date.getDate() - date.getDay());
  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    days.push({ date: d, iso: isoDate(d), inMonth: true });
  }
  return days;
}

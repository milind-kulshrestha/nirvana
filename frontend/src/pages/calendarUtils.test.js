import { describe, it, expect } from 'vitest';
import {
  EVENT_TYPE_OPTIONS,
  eventColorClass,
  groupByDate,
  filterEvents,
  monthMatrix,
  weekDays,
  nextEarnings,
  earningsThisWeek,
  formatStaleness,
} from './calendarUtils';

const ev = (over) => ({
  id: 1,
  type: 'earnings',
  title: 'NVDA Q3',
  date: '2026-06-15',
  time: 'AMC',
  ticker: 'NVDA',
  importance: 'medium',
  source: 'nasdaq',
  meta: null,
  ...over,
});

describe('eventColorClass', () => {
  it('maps earnings to the primary token', () => {
    expect(eventColorClass(ev({ type: 'earnings' }))).toContain('text-primary');
  });

  it('maps dividend to the success token', () => {
    expect(eventColorClass(ev({ type: 'dividend' }))).toContain('text-success');
  });

  it('maps high-importance macro to the destructive token', () => {
    const cls = eventColorClass(ev({ type: 'macro', importance: 'high', ticker: null }));
    expect(cls).toContain('text-destructive');
  });

  it('maps non-high macro to a non-destructive token', () => {
    const cls = eventColorClass(ev({ type: 'macro', importance: 'low', ticker: null }));
    expect(cls).not.toContain('text-destructive');
  });

  it('never emits a hardcoded hex/gray color', () => {
    for (const t of ['macro', 'earnings', 'dividend', 'ipo', 'split']) {
      const cls = eventColorClass(ev({ type: t, importance: 'high' }));
      expect(cls).not.toMatch(/#[0-9a-fA-F]{3,6}/);
      expect(cls).not.toMatch(/\bgray-\d/);
    }
  });
});

describe('groupByDate', () => {
  it('buckets events by ISO date in encounter order', () => {
    const a = ev({ id: 1, date: '2026-06-15' });
    const b = ev({ id: 2, date: '2026-06-15', ticker: 'AMD' });
    const c = ev({ id: 3, date: '2026-06-16' });
    const grouped = groupByDate([a, b, c]);
    expect(Object.keys(grouped)).toEqual(['2026-06-15', '2026-06-16']);
    expect(grouped['2026-06-15'].map((e) => e.id)).toEqual([1, 2]);
    expect(grouped['2026-06-16']).toHaveLength(1);
  });
});

describe('filterEvents', () => {
  const events = [
    ev({ id: 1, type: 'earnings', ticker: 'NVDA' }),
    ev({ id: 2, type: 'dividend', ticker: 'AAPL' }),
    ev({ id: 3, type: 'macro', ticker: null, title: 'CPI' }),
  ];

  it('returns all events when no filters are active', () => {
    expect(filterEvents(events, { types: [], ticker: '' })).toHaveLength(3);
  });

  it('keeps only the selected event types', () => {
    const out = filterEvents(events, { types: ['earnings', 'macro'], ticker: '' });
    expect(out.map((e) => e.id)).toEqual([1, 3]);
  });

  it('matches ticker case-insensitively and drops tickerless events', () => {
    const out = filterEvents(events, { types: [], ticker: 'nvda' });
    expect(out.map((e) => e.id)).toEqual([1]);
  });
});

describe('monthMatrix', () => {
  it('returns full weeks (multiples of 7) spanning the month with flags', () => {
    // June 2026: 1st is a Monday, 30 days.
    const cells = monthMatrix(2026, 5); // month is 0-indexed
    expect(cells.length % 7).toBe(0);
    const inMonth = cells.filter((c) => c.inMonth);
    expect(inMonth).toHaveLength(30);
    expect(inMonth[0].iso).toBe('2026-06-01');
    expect(inMonth[29].iso).toBe('2026-06-30');
    // Leading cells before the 1st come from May and are flagged out-of-month.
    expect(cells[0].inMonth).toBe(false);
  });
});

describe('weekDays', () => {
  it('returns the 7 days of the week containing the given date', () => {
    const days = weekDays(new Date(2026, 5, 17)); // Wed Jun 17 2026
    expect(days).toHaveLength(7);
    expect(days.map((d) => d.iso)).toContain('2026-06-17');
  });
});

const earn = (over) => ({
  id: 1,
  type: 'earnings',
  title: 'AAPL Q3',
  date: '2026-06-25',
  time: 'AMC',
  ticker: 'AAPL',
  importance: 'medium',
  source: 'nasdaq',
  meta: null,
  ...over,
});

describe('nextEarnings', () => {
  const now = new Date('2026-06-22T12:00:00Z'); // Mon Jun 22 2026

  it('returns the earliest future earnings with session + day countdown', () => {
    const events = [
      earn({ date: '2026-09-10', time: 'BMO' }),
      earn({ date: '2026-06-25', time: 'AMC' }),
    ];
    const result = nextEarnings(events, { now });
    expect(result).toEqual({ date: '2026-06-25', session: 'AMC', daysUntil: 3 });
  });

  it('returns null when there are no earnings events (absent path)', () => {
    const events = [
      { type: 'dividend', date: '2026-06-25', ticker: 'AAPL', time: null },
    ];
    expect(nextEarnings(events, { now })).toBeNull();
  });

  it('ignores earnings dates in the past', () => {
    const events = [earn({ date: '2026-06-01' }), earn({ date: '2026-07-15' })];
    expect(nextEarnings(events, { now }).date).toBe('2026-07-15');
  });

  it('reports daysUntil 0 for an earnings date today', () => {
    const events = [earn({ date: '2026-06-22' })];
    expect(nextEarnings(events, { now }).daysUntil).toBe(0);
  });
});

describe('earningsThisWeek', () => {
  const now = new Date('2026-06-22T12:00:00Z'); // Mon Jun 22 2026

  it('lists watchlist-ticker earnings reporting in the next 7 days, sorted by date', () => {
    const events = [
      earn({ ticker: 'NVDA', date: '2026-06-26' }),
      earn({ ticker: 'AAPL', date: '2026-06-24' }),
      earn({ ticker: 'TSLA', date: '2026-06-25' }), // not in watchlist
      earn({ ticker: 'AAPL', date: '2026-07-30' }), // outside 7-day window
    ];
    const result = earningsThisWeek(events, ['AAPL', 'NVDA'], { now });
    expect(result.map((e) => e.ticker)).toEqual(['AAPL', 'NVDA']);
  });

  it('matches watchlist tickers case-insensitively', () => {
    const events = [earn({ ticker: 'AAPL', date: '2026-06-24' })];
    expect(earningsThisWeek(events, ['aapl'], { now })).toHaveLength(1);
  });

  it('returns an empty list when no watchlist tickers report this week', () => {
    const events = [earn({ ticker: 'AAPL', date: '2026-06-24' })];
    expect(earningsThisWeek(events, ['NVDA'], { now })).toEqual([]);
  });
});

describe('formatStaleness', () => {
  const now = new Date('2026-06-22T12:00:00Z');

  it('returns null for a missing timestamp', () => {
    expect(formatStaleness(null, { now })).toBeNull();
  });

  it('reports a fresh refresh as not stale with a relative label', () => {
    const result = formatStaleness('2026-06-22T10:00:00Z', { now });
    expect(result.stale).toBe(false);
    expect(result.label).toMatch(/ago/);
  });

  it('flags a refresh older than the daily window as stale', () => {
    const result = formatStaleness('2026-06-20T10:00:00Z', { now });
    expect(result.stale).toBe(true);
  });
});

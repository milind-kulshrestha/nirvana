import { describe, it, expect } from 'vitest';
import { humanizeSchedule, humanizeCronTrigger, nextScheduleRun } from './schedule';

describe('humanizeSchedule', () => {
  it('daily recurring with time', () => {
    expect(humanizeSchedule({ type: 'recurring', freq: 'daily', time: '16:15' }))
      .toBe('Daily at 4:15 PM');
  });
  it('weekly recurring names the day', () => {
    expect(
      humanizeSchedule({ type: 'recurring', freq: 'weekly', day_of_week: 'mon', time: '09:30' }),
    ).toBe('Weekly on Mon at 9:30 AM');
  });
  it('monthly recurring with day_of_month "last"', () => {
    expect(
      humanizeSchedule({ type: 'recurring', freq: 'monthly', day_of_month: 'last', time: '17:00' }),
    ).toBe('Monthly on the last day at 5:00 PM');
  });
  it('event schedule reads on + when', () => {
    expect(humanizeSchedule({ type: 'event', on: 'earnings', when: 'next_morning' }))
      .toBe('On earnings, next morning');
  });
  it('null / missing → null', () => {
    expect(humanizeSchedule(null)).toBe(null);
    expect(humanizeSchedule(undefined)).toBe(null);
  });
  it('unknown shape falls back to null (never throws)', () => {
    expect(humanizeSchedule({ foo: 'bar' })).toBe(null);
  });
});

describe('nextScheduleRun', () => {
  // Fixed "now": Wed 2026-07-15 09:00 local.
  const now = new Date(2026, 6, 15, 9, 0, 0);

  it('daily today when the time is still ahead', () => {
    const d = nextScheduleRun({ type: 'recurring', freq: 'daily', time: '16:00' }, now);
    expect(d.getDate()).toBe(15);
    expect(d.getHours()).toBe(16);
  });

  it('daily rolls to tomorrow when the time has passed', () => {
    const d = nextScheduleRun({ type: 'recurring', freq: 'daily', time: '06:00' }, now);
    expect(d.getDate()).toBe(16);
  });

  it('weekly advances to the next matching weekday', () => {
    // Wed now; next Monday is the 20th.
    const d = nextScheduleRun(
      { type: 'recurring', freq: 'weekly', day_of_week: 'mon', time: '06:00' },
      now,
    );
    expect(d.getDate()).toBe(20);
    expect(d.getDay()).toBe(1);
  });

  it('monthly targets the day-of-month, rolling forward when past', () => {
    const d = nextScheduleRun(
      { type: 'recurring', freq: 'monthly', day_of_month: 1, time: '06:00' },
      now,
    );
    expect(d.getDate()).toBe(1);
    expect(d.getMonth()).toBe(7); // August (day 1 already passed in July)
  });

  it('event and unknown shapes have no computable next run', () => {
    expect(nextScheduleRun({ type: 'event', on: 'earnings', when: 'next_morning' }, now)).toBe(null);
    expect(nextScheduleRun(null, now)).toBe(null);
    expect(nextScheduleRun({ type: 'recurring', freq: 'quarterly', time: '06:00' }, now)).toBe(null);
  });
});

describe('humanizeCronTrigger', () => {
  it('mon-fri with AM time', () => {
    expect(humanizeCronTrigger({ day_of_week: 'mon-fri', hour: '6', minute: '45' })).toBe(
      'Mon–Fri at 6:45 AM ET',
    );
  });

  it('mon-fri with PM time', () => {
    expect(humanizeCronTrigger({ day_of_week: 'mon-fri', hour: '22', minute: '0' })).toBe(
      'Mon–Fri at 10:00 PM ET',
    );
  });

  it('daily (no day_of_week) with single time', () => {
    expect(humanizeCronTrigger({ hour: '5', minute: '0' })).toBe('Daily at 5:00 AM ET');
  });

  it('hourly at :05 (only minute set)', () => {
    expect(humanizeCronTrigger({ minute: '5' })).toBe('Hourly at :05 ET');
  });

  it('every-N-min pattern', () => {
    expect(humanizeCronTrigger({ minute: '*/5' })).toBe('Every 5 min');
  });

  it('multi-value hour returns null', () => {
    expect(humanizeCronTrigger({ day_of_week: 'mon-fri', hour: '9-15', minute: '0,15,30,45' })).toBe(
      null,
    );
  });

  it('multi-value minute returns null', () => {
    expect(humanizeCronTrigger({ hour: '9', minute: '0,30' })).toBe(null);
  });

  it('null/undefined → null', () => {
    expect(humanizeCronTrigger(null)).toBe(null);
    expect(humanizeCronTrigger(undefined)).toBe(null);
  });
});

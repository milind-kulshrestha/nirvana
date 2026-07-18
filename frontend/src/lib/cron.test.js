import { describe, it, expect } from 'vitest';
import { humanizeCron, nextCronRun } from './cron';

describe('humanizeCron', () => {
  it('humanizes common shapes and falls back to raw for the rest', () => {
    expect(humanizeCron(null)).toBe('manual');
    expect(humanizeCron('0 6 * * 1')).toBe('Mondays at 06:00');
    expect(humanizeCron('*/15 * * * *')).toBe('every 15 min');
    expect(humanizeCron('30 5 * * *')).toBe('daily at 05:30');
    expect(humanizeCron('0 0 1 * *')).toBe('day 1 at 00:00');
    // range/step-hour we don't model → echo the raw expression, don't lie.
    expect(humanizeCron('0 9-17 * * *')).toBe('0 9-17 * * *');
    expect(humanizeCron('not a cron')).toBe('not a cron');
  });
});

describe('nextCronRun', () => {
  it('computes the next weekly fire from a fixed now', () => {
    // 2026-07-17 is a Friday; next Monday 06:00 is 2026-07-20.
    const now = new Date('2026-07-17T10:00:00');
    const next = new Date(nextCronRun('0 6 * * 1', now));
    expect(next.getDay()).toBe(1); // Monday
    expect(next.getDate()).toBe(20);
  });

  it('rolls a daily job to tomorrow once today has passed', () => {
    const now = new Date('2026-07-17T10:00:00');
    const next = new Date(nextCronRun('0 6 * * *', now));
    expect(next.getDate()).toBe(18);
  });

  it('returns em-dash for shapes it cannot compute', () => {
    expect(nextCronRun('0 9-17 * * *')).toBe('—');
    expect(nextCronRun('garbage')).toBe('—');
  });
});

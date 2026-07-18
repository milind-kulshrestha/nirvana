import { describe, it, expect } from 'vitest';
import { humanizeCron } from './cronHuman';

describe('humanizeCron', () => {
  it('humanizes weekday evening cron', () => {
    expect(humanizeCron('0 22 * * 1-5')).toBe('Weekdays at 10:00 PM');
  });
  it('humanizes a single weekday morning', () => {
    expect(humanizeCron('30 6 * * 1')).toBe('Mondays at 6:30 AM');
  });
  it('humanizes every day and weekends', () => {
    expect(humanizeCron('0 9 * * *')).toBe('Every day at 9:00 AM');
    expect(humanizeCron('0 12 * * 0,6')).toBe('Weekends at 12:00 PM');
  });
  it('falls back to the raw expression it cannot parse', () => {
    expect(humanizeCron('*/15 * * * *')).toBe('*/15 * * * *');
    expect(humanizeCron('0 22 1 * *')).toBe('0 22 1 * *'); // day-of-month
  });
  it('returns null for empty / non-string', () => {
    expect(humanizeCron('')).toBeNull();
    expect(humanizeCron(undefined)).toBeNull();
  });
});

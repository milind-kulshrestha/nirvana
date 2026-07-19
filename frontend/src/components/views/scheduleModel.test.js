import { describe, it, expect } from 'vitest';
import { defaultSchedule, dayOfMonthOptions } from './scheduleModel';

const OPTIONS = {
  types: ['recurring', 'event'],
  freqs: ['daily', 'weekly', 'monthly', 'quarterly', 'annual'],
  days_of_week: ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'],
  day_of_month: { min: 1, max: 28, special: ['last'] },
  event_types: ['earnings'],
  event_offsets: ['same_day_evening', 'next_morning'],
};

describe('defaultSchedule', () => {
  it('recurring default uses first freq + a fixed time, no stray keys', () => {
    expect(defaultSchedule('recurring', OPTIONS)).toEqual({
      type: 'recurring',
      freq: 'daily',
      time: '09:00',
    });
  });
  it('event default uses first event type + first offset', () => {
    expect(defaultSchedule('event', OPTIONS)).toEqual({
      type: 'event',
      on: 'earnings',
      when: 'same_day_evening',
    });
  });
});

describe('dayOfMonthOptions', () => {
  it('lists min..max then the special values', () => {
    const opts = dayOfMonthOptions(OPTIONS.day_of_month);
    expect(opts[0]).toEqual({ value: 1, label: '1' });
    expect(opts[27]).toEqual({ value: 28, label: '28' });
    expect(opts[28]).toEqual({ value: 'last', label: 'last' });
    expect(opts).toHaveLength(29);
  });
});

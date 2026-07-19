// Pure state helpers for ScheduleEditor. Keeps the branchy bits (type-switch
// defaults, day-of-month option list) out of the JSX so they can be unit-tested
// the way the rest of this repo tests logic. Everything is driven off the option
// set GET /api/settings/schedule-options exports (#176) — no schedule literal
// other than the seed time lives here.

// Building a fresh schedule when the user flips the type toggle: pick the first
// option from each relevant list so the result always passes the #176 validator.
export function defaultSchedule(type, options) {
  if (type === 'event') {
    return {
      type: 'event',
      on: options.event_types[0],
      when: options.event_offsets[0],
    };
  }
  return {
    type: 'recurring',
    freq: options.freqs[0],
    time: '09:00',
  };
}

// { min, max, special:[...] } → [{value,label}] for the day-of-month <select>.
export function dayOfMonthOptions(dom) {
  const nums = [];
  for (let d = dom.min; d <= dom.max; d += 1) {
    nums.push({ value: d, label: String(d) });
  }
  for (const s of dom.special) {
    nums.push({ value: s, label: s });
  }
  return nums;
}

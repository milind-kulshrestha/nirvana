// Typed-union workflow schedule (#176) → short human string for the Automation
// panel. Mirrors the shapes app/lib/files/views.py validates; anything it can't
// read falls back to null so the caller can hide the line rather than lie.
const FREQ_LABEL = {
  daily: 'Daily',
  weekly: 'Weekly',
  monthly: 'Monthly',
  quarterly: 'Quarterly',
  annual: 'Annual',
};
const DOW_LABEL = {
  mon: 'Mon',
  tue: 'Tue',
  wed: 'Wed',
  thu: 'Thu',
  fri: 'Fri',
  sat: 'Sat',
  sun: 'Sun',
};
// JS getDay() index (0=Sun) for each schedule day token.
const DOW_INDEX = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
const WHEN_LABEL = { same_day_evening: 'same day evening', next_morning: 'next morning' };

function time12(hhmm) {
  if (typeof hhmm !== 'string' || !hhmm.includes(':')) return null;
  const [hh, mm] = hhmm.split(':');
  const h = Number(hh);
  const m = Number(mm);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  const period = h < 12 ? 'AM' : 'PM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${period}`;
}

export function humanizeSchedule(schedule) {
  if (!schedule || typeof schedule !== 'object') return null;
  if (schedule.type === 'recurring') {
    const freq = FREQ_LABEL[schedule.freq];
    const at = time12(schedule.time);
    if (!freq || !at) return null;
    let mid = '';
    if (schedule.freq === 'weekly' && DOW_LABEL[schedule.day_of_week]) {
      mid = ` on ${DOW_LABEL[schedule.day_of_week]}`;
    } else if (schedule.day_of_month === 'last') {
      mid = ' on the last day';
    } else if (typeof schedule.day_of_month === 'number') {
      mid = ` on day ${schedule.day_of_month}`;
    }
    return `${freq}${mid} at ${at}`;
  }
  if (schedule.type === 'event') {
    const when = WHEN_LABEL[schedule.when];
    if (!schedule.on || !when) return null;
    return `On ${schedule.on}, ${when}`;
  }
  return null;
}

function hhmm(time) {
  if (typeof time !== 'string' || !time.includes(':')) return null;
  const [hh, mm] = time.split(':').map(Number);
  if (Number.isNaN(hh) || Number.isNaN(mm)) return null;
  return [hh, mm];
}

// Humanize an APScheduler cron_fields dict (from /api/scheduler/jobs) into a short label.
// Returns null for complex patterns the UI can't summarize; caller falls back to raw trigger.
export function humanizeCronTrigger(cronFields) {
  if (!cronFields || typeof cronFields !== 'object') return null;
  const { day_of_week, hour, minute } = cronFields;

  // Every-N-min pattern (minute='*/5')
  if (!hour && typeof minute === 'string' && minute.startsWith('*/')) {
    const n = minute.slice(2);
    return Number.isInteger(Number(n)) ? `Every ${n} min` : null;
  }

  // Multi-value hour or minute → can't summarize cleanly
  if ((hour && (hour.includes('-') || hour.includes(','))) || (minute && minute.includes(','))) {
    return null;
  }

  // Hourly: no hour set, single minute value
  if (!hour && minute && !minute.includes('*')) {
    const m = Number(minute);
    if (!Number.isNaN(m)) return `Hourly at :${String(m).padStart(2, '0')} ET`;
  }

  // Single scheduled time
  if (hour && minute !== undefined && minute !== null) {
    const h = Number(hour);
    const m = Number(minute);
    if (Number.isNaN(h) || Number.isNaN(m)) return null;
    const period = h < 12 ? 'AM' : 'PM';
    const h12 = h % 12 === 0 ? 12 : h % 12;
    const timeStr = `${h12}:${String(m).padStart(2, '0')} ${period} ET`;
    if (day_of_week === 'mon-fri') return `Mon–Fri at ${timeStr}`;
    return `Daily at ${timeStr}`;
  }

  return null;
}

// Next fire time for a recurring schedule as a Date, or null when it can't be
// computed (event schedules, quarterly/annual, or a malformed shape) so the
// caller degrades to "—".
// ponytail: covers the daily/weekly/monthly shapes the old cron dashboard did;
// quarterly/annual need month+day math — add when a workflow actually uses one.
export function nextScheduleRun(schedule, now = new Date()) {
  if (!schedule || schedule.type !== 'recurring') return null;
  const time = hhmm(schedule.time);
  if (!time) return null;
  const [h, m] = time;

  const next = new Date(now);
  next.setSeconds(0, 0);
  next.setHours(h, m);

  if (schedule.freq === 'daily') {
    if (next <= now) next.setDate(next.getDate() + 1);
    return next;
  }

  if (schedule.freq === 'weekly') {
    const target = DOW_INDEX[schedule.day_of_week];
    if (target == null) return null;
    let add = (target - next.getDay() + 7) % 7;
    if (add === 0 && next <= now) add = 7;
    next.setDate(next.getDate() + add);
    return next;
  }

  if (schedule.freq === 'monthly') {
    const dom = schedule.day_of_month;
    // 'last' day-of-month: end of the current month, rolling to next if passed.
    if (dom === 'last') {
      next.setDate(1);
      next.setMonth(next.getMonth() + 1, 0); // day 0 of next month = last of this
      next.setHours(h, m, 0, 0);
      if (next <= now) {
        next.setMonth(next.getMonth() + 2, 0);
        next.setHours(h, m, 0, 0);
      }
      return next;
    }
    if (!Number.isInteger(dom)) return null;
    next.setDate(dom);
    if (next <= now) next.setMonth(next.getMonth() + 1);
    return next;
  }

  return null;
}

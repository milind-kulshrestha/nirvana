import { Label } from '../ui/label';
import { defaultSchedule, dayOfMonthOptions } from './scheduleModel';

// Controlled editor for a workflow's typed-union schedule (#176). `value` is the
// schedule object, `options` is the set from GET /api/settings/schedule-options,
// `onChange` receives the next object. No hardcoded schedule literals — every
// choice comes from `options` (AC #3).

const SELECT_CLS =
  'w-full px-3 py-2 rounded-md border border-border bg-background text-sm ' +
  'focus:outline-none focus:ring-2 focus:ring-ring disabled:opacity-50';

const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const humanizeToken = (s) => cap(String(s).replace(/_/g, ' '));

function TypeToggle({ type, options, onPick, disabled }) {
  const LABEL = { recurring: 'On a schedule', event: 'On an event' };
  return (
    <div className="inline-flex rounded-md border border-border overflow-hidden">
      {options.types.map((t) => (
        <button
          key={t}
          type="button"
          disabled={disabled}
          onClick={() => onPick(t)}
          className={`px-3 py-1.5 text-xs transition-colors disabled:opacity-50 ${
            type === t
              ? 'bg-primary text-primary-foreground'
              : 'bg-background text-foreground hover:bg-muted'
          }`}
        >
          {LABEL[t] ?? humanizeToken(t)}
        </button>
      ))}
    </div>
  );
}

export function ScheduleEditor({ value, options, onChange, disabled }) {
  const schedule = value ?? defaultSchedule('recurring', options);
  const set = (patch) => onChange({ ...schedule, ...patch });

  const pickType = (type) => {
    if (type === schedule.type) return;
    onChange(defaultSchedule(type, options));
  };

  const needsDayOfWeek = schedule.freq === 'weekly';
  const needsDayOfMonth = ['monthly', 'quarterly', 'annual'].includes(schedule.freq);

  return (
    <div className="space-y-3">
      <TypeToggle type={schedule.type} options={options} onPick={pickType} disabled={disabled} />

      {schedule.type === 'recurring' ? (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="sched-freq">Frequency</Label>
            <select
              id="sched-freq"
              aria-label="Frequency"
              className={SELECT_CLS}
              value={schedule.freq}
              disabled={disabled}
              onChange={(e) => set({ freq: e.target.value })}
            >
              {options.freqs.map((f) => (
                <option key={f} value={f}>
                  {cap(f)}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="sched-time">Time (ET)</Label>
            <input
              id="sched-time"
              type="time"
              aria-label="Time"
              className={SELECT_CLS}
              value={schedule.time ?? '09:00'}
              disabled={disabled}
              onChange={(e) => set({ time: e.target.value })}
            />
          </div>

          {needsDayOfWeek && (
            <div className="space-y-1.5">
              <Label htmlFor="sched-dow">Day of week</Label>
              <select
                id="sched-dow"
                aria-label="Day of week"
                className={SELECT_CLS}
                value={schedule.day_of_week ?? options.days_of_week[0]}
                disabled={disabled}
                onChange={(e) => set({ day_of_week: e.target.value })}
              >
                {options.days_of_week.map((d) => (
                  <option key={d} value={d}>
                    {cap(d)}
                  </option>
                ))}
              </select>
            </div>
          )}

          {needsDayOfMonth && (
            <div className="space-y-1.5">
              <Label htmlFor="sched-dom">Day of month</Label>
              <select
                id="sched-dom"
                aria-label="Day of month"
                className={SELECT_CLS}
                value={schedule.day_of_month ?? options.day_of_month.min}
                disabled={disabled}
                onChange={(e) => {
                  const v = e.target.value;
                  set({ day_of_month: /^\d+$/.test(v) ? Number(v) : v });
                }}
              >
                {dayOfMonthOptions(options.day_of_month).map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="sched-event">Event</Label>
            <select
              id="sched-event"
              aria-label="Event"
              className={SELECT_CLS}
              value={schedule.on}
              disabled={disabled}
              onChange={(e) => set({ on: e.target.value })}
            >
              {options.event_types.map((t) => (
                <option key={t} value={t}>
                  {cap(t)}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="sched-when">When</Label>
            <select
              id="sched-when"
              aria-label="When"
              className={SELECT_CLS}
              value={schedule.when}
              disabled={disabled}
              onChange={(e) => set({ when: e.target.value })}
            >
              {options.event_offsets.map((w) => (
                <option key={w} value={w}>
                  {humanizeToken(w)}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
    </div>
  );
}

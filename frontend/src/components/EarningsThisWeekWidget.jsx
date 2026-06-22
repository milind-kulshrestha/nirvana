import { useMemo } from 'react';
import { CalendarClock } from 'lucide-react';

import { earningsThisWeek } from '../pages/calendarUtils';

/**
 * "Earnings this week" widget for the calendar page: lists the watchlist tickers
 * reporting in the next 7 days, sorted by date. `events` is the calendar payload
 * (earnings included); `tickers` is the flat set of watchlist symbols.
 */
export default function EarningsThisWeekWidget({ events = [], tickers = [] }) {
  const rows = useMemo(() => earningsThisWeek(events, tickers), [events, tickers]);

  return (
    <section className="rounded-lg border border-border bg-card p-4">
      <div className="mb-3 flex items-center gap-2">
        <CalendarClock className="h-4 w-4 text-primary" strokeWidth={1.75} />
        <h2 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          Earnings this week
        </h2>
      </div>
      {rows.length === 0 ? (
        <p className="text-xs italic text-muted-foreground">
          No watchlist earnings in the next 7 days.
        </p>
      ) : (
        <ul className="space-y-1.5">
          {rows.map((e) => (
            <li
              key={`${e.ticker}:${e.date}`}
              className="flex items-center justify-between text-sm"
            >
              <span className="font-mono font-medium text-foreground">{e.ticker}</span>
              <span className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>
                  {new Date(`${e.date}T00:00:00`).toLocaleDateString(undefined, {
                    month: 'short',
                    day: 'numeric',
                  })}
                </span>
                {e.time && (
                  <span className="rounded bg-primary/10 px-1.5 py-0.5 font-medium text-primary">
                    {e.time}
                  </span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

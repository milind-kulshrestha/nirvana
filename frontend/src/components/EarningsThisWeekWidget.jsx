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
    <section className="surface-card rounded-xl overflow-hidden">
      <div className="px-4 py-2.5 border-b border-border/75 bg-surface/40 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CalendarClock className="h-3.5 w-3.5 text-primary" strokeWidth={1.75} />
          <h2 className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-foreground">
            Earnings this week
          </h2>
        </div>
        {rows.length > 0 && (
          <span className="text-[10.5px] font-mono font-semibold tabular-nums px-1.5 py-0.5 rounded bg-primary/15 text-primary">
            {rows.length}
          </span>
        )}
      </div>
      <div className="px-4 py-3">
        {rows.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No watchlist earnings in the next 7 days.
          </p>
        ) : (
          <ul className="divide-y divide-border/50">
            {rows.map((e) => (
              <li
                key={`${e.ticker}:${e.date}`}
                className="flex items-center justify-between py-2 first:pt-0 last:pb-0 text-xs"
              >
                <span className="font-mono font-bold text-[12.5px] text-foreground">
                  {e.ticker}
                </span>
                <span className="flex items-center gap-2 font-mono text-[11px] tabular-nums text-muted-foreground">
                  <span>
                    {new Date(`${e.date}T00:00:00`).toLocaleDateString(undefined, {
                      month: 'short',
                      day: 'numeric',
                    })}
                  </span>
                  {e.time && (
                    <span className="rounded-md bg-primary/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary ring-1 ring-inset ring-primary/25">
                      {e.time}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

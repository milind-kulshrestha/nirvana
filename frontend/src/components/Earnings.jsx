import { useEffect, useState } from 'react';
import { CalendarClock } from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts';

import { API_BASE } from '../config';
import { nextEarnings, isoDate } from '../pages/calendarUtils';

/** "in 3 days" / "Tomorrow" / "Today" countdown copy for the next report. */
function countdownLabel(daysUntil) {
  if (daysUntil <= 0) return 'Today';
  if (daysUntil === 1) return 'Tomorrow';
  return `in ${daysUntil} days`;
}

/**
 * Upcoming-earnings header for the watchlist earnings tab. Fetches the ticker's
 * next earnings event from the calendar API and renders date + session +
 * countdown. Renders nothing when no symbol or no upcoming report (graceful).
 */
function NextEarnings({ symbol }) {
  const [next, setNext] = useState(null);

  useEffect(() => {
    if (!symbol) return;
    let cancelled = false;
    const from = isoDate(new Date());
    fetch(
      `${API_BASE}/api/calendar/events?type=earnings&ticker=${encodeURIComponent(symbol)}&from=${from}`,
      { credentials: 'include' },
    )
      .then((res) => (res.ok ? res.json() : { events: [] }))
      .then((data) => {
        if (!cancelled) setNext(nextEarnings(data.events || []));
      })
      .catch(() => {
        if (!cancelled) setNext(null);
      });
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  if (!next) return null;

  const dateLabel = new Date(`${next.date}T00:00:00`).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  return (
    <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-3">
      <CalendarClock className="h-4 w-4 text-primary" strokeWidth={1.75} />
      <span className="text-xs uppercase tracking-wide text-muted-foreground">
        Next report
      </span>
      <span className="text-sm font-medium text-foreground">{dateLabel}</span>
      {next.session && (
        <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs font-medium text-primary">
          {next.session}
        </span>
      )}
      <span className="text-xs text-muted-foreground">
        {countdownLabel(next.daysUntil)}
      </span>
    </div>
  );
}

function formatLargeNumber(value) {
  if (value == null) return '—';
  const abs = Math.abs(value);
  if (abs >= 1e12) return `$${(value / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(value / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(value / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${(value / 1e3).toFixed(0)}K`;
  return `$${value.toFixed(0)}`;
}

function formatDollar(value) {
  if (value == null) return '—';
  return `$${value.toFixed(2)}`;
}

function formatQuarterLabel(item) {
  // e.g. "Q1 2025"
  const period = item.period || '';
  const year = item.fiscal_year || '';
  if (period && year) return `${period} ${year}`;
  if (item.date) return item.date.slice(0, 7);
  return '—';
}

function yearFromDate(dateStr) {
  if (!dateStr) return '—';
  return dateStr.slice(0, 4);
}

function CustomTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  const data = payload[0].payload;
  return (
    <div
      className="rounded-lg px-3 py-2 text-xs shadow-lg border"
      style={{
        backgroundColor: 'hsl(var(--card))',
        borderColor: 'hsl(var(--border))',
        color: 'hsl(var(--foreground))',
      }}
    >
      <div className="font-medium mb-1">{label}</div>
      <div>EPS: {formatDollar(data.eps_diluted ?? data.eps)}</div>
      <div>Revenue: {formatLargeNumber(data.revenue)}</div>
      <div>Net Income: {formatLargeNumber(data.net_income)}</div>
    </div>
  );
}

export default function Earnings({ data, symbol }) {
  if (!data || (!data.quarterly?.length && !data.forward?.length)) {
    return (
      <div className="space-y-4">
        <NextEarnings symbol={symbol} />
        <div className="flex items-center justify-center py-12 text-sm text-muted-foreground">
          No earnings data available
        </div>
      </div>
    );
  }

  // Reverse quarterly so oldest is first (left-to-right chronological)
  const chartData = [...(data.quarterly || [])]
    .reverse()
    .map((item) => ({
      ...item,
      label: formatQuarterLabel(item),
      epsValue: item.eps_diluted ?? item.eps ?? 0,
    }));

  return (
    <div className="space-y-4">
      <NextEarnings symbol={symbol} />

      {/* EPS Bar Chart */}
      {chartData.length > 0 && (
        <div className="bg-card rounded-lg p-4">
          <h3 className="text-xs text-muted-foreground font-medium uppercase tracking-wide mb-3">
            Quarterly EPS
          </h3>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={chartData} margin={{ top: 5, right: 10, left: 10, bottom: 5 }}>
              <CartesianGrid
                strokeDasharray="3 3"
                stroke="hsl(var(--border))"
                vertical={false}
              />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: 'hsl(var(--muted-foreground))' }}
                axisLine={{ stroke: 'hsl(var(--border))' }}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 11, fill: 'hsl(var(--muted-foreground))' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `$${v.toFixed(2)}`}
              />
              <Tooltip content={<CustomTooltip />} cursor={{ fill: 'hsl(var(--muted) / 0.5)' }} />
              <Bar dataKey="epsValue" radius={[4, 4, 0, 0]} maxBarSize={48}>
                {chartData.map((entry, index) => (
                  <Cell
                    key={index}
                    fill={
                      entry.epsValue >= 0
                        ? 'hsl(var(--success))'
                        : 'hsl(var(--destructive))'
                    }
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Forward Estimates Table */}
      {data.forward?.length > 0 && (
        <div className="bg-card rounded-lg overflow-hidden">
          <div className="px-4 py-2 border-b border-border">
            <h3 className="text-xs text-muted-foreground font-medium uppercase tracking-wide">
              Forward Estimates
            </h3>
          </div>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground uppercase tracking-wide">
                <th className="px-4 py-2">Year</th>
                <th className="px-4 py-2 text-right">Revenue</th>
                <th className="px-4 py-2 text-right">EPS</th>
                <th className="px-4 py-2 text-right hidden sm:table-cell">EBITDA</th>
              </tr>
            </thead>
            <tbody>
              {data.forward.map((est, i) => (
                <tr key={i} className="border-b border-border last:border-0 hover:bg-muted/50">
                  <td className="px-4 py-2 font-mono text-xs">{yearFromDate(est.date)}</td>
                  <td className="px-4 py-2 text-right font-mono">
                    {formatLargeNumber(est.revenue_avg)}
                  </td>
                  <td className="px-4 py-2 text-right font-mono">
                    <span>{formatDollar(est.eps_avg)}</span>
                    {est.eps_low != null && est.eps_high != null && (
                      <span className="text-muted-foreground text-xs ml-1">
                        ({formatDollar(est.eps_low)} - {formatDollar(est.eps_high)})
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2 text-right font-mono hidden sm:table-cell">
                    {formatLargeNumber(est.ebitda_avg)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

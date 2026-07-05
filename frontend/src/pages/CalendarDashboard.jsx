import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, RefreshCw, Search, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { API_BASE } from '../config';
import EarningsThisWeekWidget from '../components/EarningsThisWeekWidget';
import {
  EVENT_TYPE_OPTIONS,
  eventColorClass,
  filterEvents,
  formatStaleness,
  groupByDate,
  isoDate,
  monthMatrix,
  weekDays,
} from './calendarUtils';
import { selectedClasses } from '../lib/selectedState';

const VIEWS = ['month', 'week', 'day'];
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const ALL_TYPES = EVENT_TYPE_OPTIONS.map((t) => t.value);
const MONTH_FMT = { month: 'long', year: 'numeric' };
const DAY_FMT = { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' };

// The day cells visible for the active view — month grid, week strip, or a
// single day. Drives both rendering and the API fetch window.
function cellsFor(view, anchor) {
  if (view === 'month') return monthMatrix(anchor.getFullYear(), anchor.getMonth());
  if (view === 'week') return weekDays(anchor);
  return [{ date: anchor, iso: isoDate(anchor), inMonth: true }];
}

// P5 (#116, finding 25): a 1-letter type prefix so event type survives without
// relying on color (E)arnings / (D)ividend / (S)plit, ▸ for anything else.
const TYPE_PREFIX = { earnings: 'E', dividend: 'D', split: 'S' };
const typePrefix = (type) => TYPE_PREFIX[type] || '▸';

// One event pill — color resolved from semantic tokens via eventColorClass.
function EventPill({ event, onClick }) {
  return (
    <button
      onClick={onClick}
      title={`${event.title}${event.time ? ` · ${event.time}` : ''}`}
      className={`block w-full truncate text-left text-xs leading-tight px-1.5 py-0.5 rounded border ${eventColorClass(event)}`}
    >
      <span className="font-semibold mr-1 opacity-70">{typePrefix(event.type)}</span>
      {event.ticker || event.title}
    </button>
  );
}

// Detail panel listing the full events for a selected day.
function DayDetail({ iso, events, onClose }) {
  const label = iso
    ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, DAY_FMT)
    : '';
  return (
    <aside className="absolute right-0 top-0 bottom-0 z-20 w-80 border-l border-border bg-card flex flex-col shadow-xl animate-in slide-in-from-right duration-200">
      <div className="flex items-center justify-between px-4 h-12 border-b border-border">
        <span className="text-sm font-medium text-foreground truncate">{label}</span>
        {onClose && (
          <button
            onClick={onClose}
            className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted"
            aria-label="Close day detail"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        )}
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {events.length === 0 && (
          <p className="text-sm text-muted-foreground italic px-1 py-2">No events.</p>
        )}
        {events.map((e) => (
          <div key={e.id} className={`rounded-md border p-2 ${eventColorClass(e)}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide">{e.type}</span>
              {e.time && <span className="text-[11px] opacity-80">{e.time}</span>}
            </div>
            <div className="mt-1 text-sm font-medium text-foreground">{e.title}</div>
            {e.ticker && (
              <div className="text-xs font-mono text-muted-foreground">{e.ticker}</div>
            )}
          </div>
        ))}
      </div>
    </aside>
  );
}

export default function CalendarDashboard() {
  const [view, setView] = useState('month');
  const [anchor, setAnchor] = useState(() => new Date());
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastRefreshed, setLastRefreshed] = useState(null);
  const [activeTypes, setActiveTypes] = useState(() => new Set(ALL_TYPES));
  const [ticker, setTicker] = useState('');
  const [selectedDay, setSelectedDay] = useState(null);
  const [watchlistTickers, setWatchlistTickers] = useState([]);

  const cells = useMemo(() => cellsFor(view, anchor), [view, anchor]);
  const range = useMemo(
    () => ({ from: cells[0].iso, to: cells[cells.length - 1].iso }),
    [cells],
  );

  const fetchEvents = useCallback(async () => {
    setLoading(true);
    try {
      const url = `${API_BASE}/api/calendar/events?from=${range.from}&to=${range.to}`;
      const res = await fetch(url, { credentials: 'include' });
      if (!res.ok) throw new Error('Failed to load calendar events');
      const data = await res.json();
      setEvents(data.events || []);
      setLastRefreshed(data.meta?.last_refreshed ?? null);
    } catch {
      setEvents([]);
    } finally {
      setLoading(false);
    }
  }, [range.from, range.to]);

  useEffect(() => {
    fetchEvents();
  }, [fetchEvents]);

  // Flat set of watchlist symbols, for the "earnings this week" widget.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/watchlists`, { credentials: 'include' });
        const lists = res.ok ? await res.json() : [];
        if (!Array.isArray(lists)) return;
        const itemLists = await Promise.all(
          lists.map(async (wl) => {
            const r = await fetch(`${API_BASE}/api/watchlists/${wl.id}/items`, {
              credentials: 'include',
            });
            return r.ok ? await r.json() : [];
          }),
        );
        if (cancelled) return;
        const symbols = new Set();
        for (const items of itemLists) {
          if (Array.isArray(items)) {
            for (const it of items) if (it.symbol) symbols.add(it.symbol);
          }
        }
        setWatchlistTickers([...symbols]);
      } catch {
        if (!cancelled) setWatchlistTickers([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await fetch(`${API_BASE}/api/calendar/refresh`, {
        method: 'POST',
        credentials: 'include',
      });
      await fetchEvents();
    } finally {
      setRefreshing(false);
    }
  };

  // Client-side filtering for instant toggles (server also filters by range).
  const visible = useMemo(() => {
    if (activeTypes.size === 0) return [];
    const types = activeTypes.size === ALL_TYPES.length ? [] : [...activeTypes];
    return filterEvents(events, { types, ticker });
  }, [events, activeTypes, ticker]);

  const grouped = useMemo(() => groupByDate(visible), [visible]);

  const toggleType = (value) =>
    setActiveTypes((prev) => {
      const next = new Set(prev);
      if (next.has(value)) next.delete(value);
      else next.add(value);
      return next;
    });

  const step = (dir) => {
    setAnchor((prev) => {
      const d = new Date(prev);
      if (view === 'month') d.setMonth(d.getMonth() + dir);
      else if (view === 'week') d.setDate(d.getDate() + 7 * dir);
      else d.setDate(d.getDate() + dir);
      return d;
    });
  };

  const periodLabel = useMemo(() => {
    if (view === 'day') return anchor.toLocaleDateString(undefined, DAY_FMT);
    if (view === 'week') {
      const days = weekDays(anchor);
      const a = days[0].date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
      const b = days[6].date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
      return `${a} – ${b}`;
    }
    return anchor.toLocaleDateString(undefined, MONTH_FMT);
  }, [view, anchor]);

  const detailIso = selectedDay || (view === 'day' ? range.from : null);
  const detailEvents = detailIso ? grouped[detailIso] || [] : [];

  return (
    <div className="relative flex h-screen bg-background">
      <div className="flex-1 flex flex-col min-w-0">
        {/* Toolbar */}
        <header className="border-b border-border px-4 py-3 space-y-3">
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-lg font-semibold text-foreground mr-2">Calendar</h1>

            {/* View toggle */}
            <div className="inline-flex rounded-md border border-border overflow-hidden">
              {VIEWS.map((v) => (
                <button
                  key={v}
                  onClick={() => setView(v)}
                  className={`px-3 py-1 text-sm capitalize transition-colors ${
                    view === v
                      ? `${selectedClasses} font-medium`
                      : 'text-muted-foreground hover:text-foreground hover:bg-muted'
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>

            {/* Period nav */}
            <div className="inline-flex items-center gap-1">
              <button
                onClick={() => step(-1)}
                className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted"
                aria-label="Previous period"
              >
                <ChevronLeft className="h-4 w-4" strokeWidth={1.75} />
              </button>
              <span className="text-sm text-foreground min-w-[9rem] text-center tabular-nums">
                {periodLabel}
              </span>
              <button
                onClick={() => step(1)}
                className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted"
                aria-label="Next period"
              >
                <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
              </button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setAnchor(new Date())}
                className="text-muted-foreground"
              >
                Today
              </Button>
            </div>

            <div className="flex-1" />

            {(() => {
              const staleness = formatStaleness(lastRefreshed);
              if (!staleness) return null;
              return (
                <span
                  className={`flex items-center gap-1 text-xs ${
                    staleness.stale ? 'text-warning' : 'text-muted-foreground'
                  }`}
                  title={new Date(lastRefreshed).toLocaleString()}
                >
                  {staleness.stale && (
                    <AlertTriangle className="h-3 w-3" strokeWidth={2} />
                  )}
                  {staleness.label}
                </span>
              );
            })()}
            <Button variant="outline" size="sm" onClick={handleRefresh} disabled={refreshing}>
              <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} strokeWidth={1.75} />
              Refresh
            </Button>
          </div>

          {/* Filters */}
          <div className="flex items-center gap-2 flex-wrap">
            {EVENT_TYPE_OPTIONS.map((t) => {
              const on = activeTypes.has(t.value);
              return (
                <button
                  key={t.value}
                  onClick={() => toggleType(t.value)}
                  aria-pressed={on}
                  className={`px-2.5 py-1 text-xs rounded-full border transition-colors ${
                    on
                      ? `${selectedClasses} border-transparent font-medium`
                      : 'bg-transparent text-muted-foreground border-border hover:text-foreground'
                  }`}
                >
                  {t.label}
                </button>
              );
            })}
            <div className="relative ml-auto">
              <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.75} />
              <Input
                type="search"
                value={ticker}
                onChange={(e) => setTicker(e.target.value)}
                placeholder="Search ticker…"
                className="h-8 w-44 pl-7 text-sm"
              />
            </div>
          </div>
        </header>

        {/* Grid */}
        <div className="flex-1 overflow-auto p-4">
          {/* "Never loaded" is distinct from "no events in this range": a null
              refresh marker means the cache has never successfully populated
              (every source was transiently down/skipped), not that the window
              is genuinely event-free. */}
          {!lastRefreshed && !loading && (
            <div className="mb-4 flex items-center gap-2 rounded-md border border-warning/30 bg-warning/10 px-3 py-2 text-sm text-warning">
              <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={2} />
              <span>
                Calendar data hasn’t loaded yet. Click Refresh to populate events —
                an empty grid here means the cache is unpopulated, not that there
                are no events.
              </span>
            </div>
          )}
          {watchlistTickers.length > 0 && (
            <div className="mb-4 max-w-sm">
              <EarningsThisWeekWidget events={events} tickers={watchlistTickers} />
            </div>
          )}
          {view === 'day' ? (
            <DayList iso={range.from} events={detailEvents} />
          ) : (
            // P3 (#114): cross-fade month↔week so the row-height change
            // (112↔256px) doesn't hard-jump. Keyed on view to re-trigger.
            <div key={view} className="animate-in fade-in duration-[250ms]">
              <CalendarGrid
                view={view}
                cells={cells}
                anchor={anchor}
                grouped={grouped}
                onSelectDay={setSelectedDay}
                selectedDay={selectedDay}
              />
            </div>
          )}
          {loading && (
            <p className="text-xs text-muted-foreground mt-2">Loading events…</p>
          )}
        </div>
      </div>

      {detailIso && view !== 'day' && (
        <DayDetail iso={detailIso} events={detailEvents} onClose={() => setSelectedDay(null)} />
      )}
    </div>
  );
}

// Day view — a simple vertical list of the day's events.
function DayList({ iso, events }) {
  return (
    <div className="max-w-2xl mx-auto space-y-2">
      <h2 className="text-sm font-medium text-muted-foreground mb-2">
        {new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, DAY_FMT)}
      </h2>
      {events.length === 0 && (
        <p className="text-sm text-muted-foreground italic">No events this day.</p>
      )}
      {events.map((e) => (
        <div key={e.id} className={`rounded-md border p-3 ${eventColorClass(e)}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide">{e.type}</span>
            {e.time && <span className="text-xs opacity-80">{e.time}</span>}
          </div>
          <div className="mt-1 text-sm font-medium text-foreground">{e.title}</div>
          {e.ticker && <div className="text-xs font-mono text-muted-foreground">{e.ticker}</div>}
        </div>
      ))}
    </div>
  );
}

// Month grid / week strip of day cells with their event pills.
function CalendarGrid({ view, cells, grouped, onSelectDay, selectedDay }) {
  const today = isoDate(new Date());
  return (
    <div>
      <div className="grid grid-cols-7 mb-1">
        {WEEKDAYS.map((d) => (
          <div key={d} className="px-2 py-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
            {d}
          </div>
        ))}
      </div>
      <div className={`grid grid-cols-7 gap-px bg-border rounded-md overflow-hidden ${view === 'week' ? 'auto-rows-[16rem]' : 'auto-rows-[7rem]'}`}>
        {cells.map((cell) => {
          const dayEvents = grouped[cell.iso] || [];
          const isToday = cell.iso === today;
          const isSelected = cell.iso === selectedDay;
          return (
            <button
              key={cell.iso}
              onClick={() => onSelectDay(cell.iso)}
              className={`flex flex-col text-left bg-background p-1 overflow-hidden transition-colors hover:bg-muted/50 ${
                cell.inMonth ? '' : 'opacity-40'
              } ${isSelected ? 'ring-2 ring-inset ring-primary' : ''}`}
            >
              <span
                className={`text-xs mb-1 ${
                  isToday
                    ? 'font-bold text-primary'
                    : cell.inMonth
                      ? 'text-foreground'
                      : 'text-muted-foreground'
                }`}
              >
                {cell.date.getDate()}
              </span>
              <div className="space-y-0.5 overflow-hidden">
                {dayEvents.slice(0, view === 'week' ? 12 : 3).map((e) => (
                  <EventPill key={e.id} event={e} onClick={(ev) => { ev.stopPropagation(); onSelectDay(cell.iso); }} />
                ))}
                {dayEvents.length > (view === 'week' ? 12 : 3) && (
                  <span className="block text-[10px] text-muted-foreground px-1">
                    +{dayEvents.length - (view === 'week' ? 12 : 3)} more
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

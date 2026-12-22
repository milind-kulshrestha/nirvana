import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, RefreshCw, Search, Sparkles, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { API_BASE } from '../config';
import PageHeader from '../components/PageHeader';
import EarningsThisWeekWidget from '../components/EarningsThisWeekWidget';
import useChatStore from '../stores/chatStore';
import useLayoutStore from '../stores/layoutStore';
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

function cellsFor(view, anchor) {
  if (view === 'month') return monthMatrix(anchor.getFullYear(), anchor.getMonth());
  if (view === 'week') return weekDays(anchor);
  return [{ date: anchor, iso: isoDate(anchor), inMonth: true }];
}

const TYPE_PREFIX = { earnings: 'E', dividend: 'D', split: 'S' };
const typePrefix = (type) => TYPE_PREFIX[type] || '▸';

function EventPill({ event, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={`${event.title}${event.time ? ` · ${event.time}` : ''}`}
      className={`block w-full truncate text-left text-[11px] font-mono leading-tight px-1.5 py-0.5 rounded-md border transition-opacity hover:opacity-90 ${eventColorClass(event)}`}
    >
      <span className="font-bold mr-1 opacity-70">{typePrefix(event.type)}</span>
      {event.ticker || event.title}
    </button>
  );
}

function DayDetail({ iso, events, onClose, onAskEvent }) {
  const label = iso
    ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, DAY_FMT)
    : '';
  return (
    <aside className="absolute right-0 top-0 bottom-0 z-20 w-80 border-l border-border/80 bg-popover/95 backdrop-blur-xl flex flex-col shadow-2xl animate-in slide-in-from-right duration-200">
      <div className="flex items-center justify-between px-4 h-12 border-b border-border/80 bg-surface/50">
        <span className="text-xs font-semibold text-foreground truncate">{label}</span>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent"
            aria-label="Close day detail"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        )}
      </div>
      <div className="flex-1 overflow-y-auto p-3.5 space-y-2.5">
        {events.length === 0 && (
          <p className="text-xs text-muted-foreground italic px-1 py-4 text-center">No events.</p>
        )}
        {events.map((e) => (
          <div key={e.id} className={`rounded-xl border p-3 ${eventColorClass(e)}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10px] font-mono font-bold uppercase tracking-[0.08em]">{e.type}</span>
              {e.time && <span className="text-[10.5px] font-mono opacity-80">{e.time}</span>}
            </div>
            <div className="mt-1 text-[13px] font-semibold text-foreground">{e.title}</div>
            <div className="mt-1.5 flex items-center justify-between gap-2">
              {e.ticker ? (
                <span className="text-[11px] font-mono text-muted-foreground">{e.ticker}</span>
              ) : (
                <span />
              )}
              {onAskEvent && (
                <button
                  type="button"
                  onClick={() => onAskEvent(e)}
                  className="inline-flex items-center gap-1 text-[10.5px] font-medium text-primary hover:underline"
                >
                  <Sparkles className="h-3 w-3" />
                  Ask AI
                </button>
              )}
            </div>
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
  const openAgentDrawer = useLayoutStore((s) => s.openAgentDrawer);
  const sendMessage = useChatStore((s) => s.sendMessage);

  const handleReviewCatalysts = () => {
    openAgentDrawer();
    sendMessage(
      `Review my upcoming market catalysts (${periodLabel}): highlight earnings, macro releases, and dividend dates affecting my portfolio and watchlists.`,
    );
  };

  const handleAskEvent = (event) => {
    openAgentDrawer();
    sendMessage(
      event.ticker
        ? `Brief me on the upcoming ${event.type} event for ${event.ticker} (${event.title} on ${event.date}): key expectations and what to watch.`
        : `Brief me on the upcoming macro event "${event.title}" on ${event.date} and how it could impact my holdings.`,
    );
  };

  const staleness = formatStaleness(lastRefreshed);

  return (
    <div className="relative flex min-h-full">
      <div className="flex-1 flex flex-col min-w-0 max-w-[1600px] mx-auto w-full px-5 py-5 space-y-4">
        <PageHeader
          title="Calendar"
          subtitle="Earnings dates, macro releases, dividends, and corporate catalysts"
          actions={
            <>
              {staleness && (
                <span
                  className={`flex items-center gap-1 text-[11px] font-mono ${
                    staleness.stale ? 'text-warning' : 'text-muted-foreground'
                  }`}
                  title={new Date(lastRefreshed).toLocaleString()}
                >
                  {staleness.stale && <AlertTriangle className="h-3 w-3" strokeWidth={2} />}
                  {staleness.label}
                </span>
              )}
              <Button size="sm" onClick={handleReviewCatalysts} className="h-8">
                <Sparkles className="h-3.5 w-3.5" />
                Review with AI
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={handleRefresh}
                disabled={refreshing}
                className="h-8 bg-card border-border/85 hover:bg-accent"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin text-primary' : ''}`}
                  strokeWidth={1.75}
                />
                Refresh
              </Button>
            </>
          }
        />

        {/* Obsidian Command Toolbar */}
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            {/* View toggle */}
            <div className="inline-flex rounded-lg bg-secondary/80 border border-border/80 p-0.5 gap-0.5">
              {VIEWS.map((v) => (
                <button
                  type="button"
                  key={v}
                  onClick={() => setView(v)}
                  className={`px-3 py-1 rounded-md text-xs capitalize transition-all ${
                    view === v
                      ? `${selectedClasses} font-semibold`
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>

            {/* Period nav */}
            <div className="inline-flex items-center gap-1 bg-card border border-border/80 rounded-lg px-1 py-0.5">
              <button
                type="button"
                onClick={() => step(-1)}
                className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent"
                aria-label="Previous period"
              >
                <ChevronLeft className="h-4 w-4" strokeWidth={1.75} />
              </button>
              <span className="text-xs font-semibold text-foreground min-w-[9.5rem] text-center tabular-nums px-1">
                {periodLabel}
              </span>
              <button
                type="button"
                onClick={() => step(1)}
                className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent"
                aria-label="Next period"
              >
                <ChevronRight className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>

            <Button
              variant="ghost"
              size="sm"
              onClick={() => setAnchor(new Date())}
              className="h-8 text-xs text-muted-foreground hover:text-foreground"
            >
              Today
            </Button>
          </div>

          {/* Type Filters + Ticker Search */}
          <div className="flex items-center gap-1.5 flex-wrap">
            {EVENT_TYPE_OPTIONS.map((t) => {
              const on = activeTypes.has(t.value);
              return (
                <button
                  type="button"
                  key={t.value}
                  onClick={() => toggleType(t.value)}
                  aria-pressed={on}
                  className={`px-2.5 py-1 text-[11.5px] rounded-lg border transition-all ${
                    on
                      ? `${selectedClasses} border-transparent font-semibold`
                      : 'bg-card/60 text-muted-foreground border-border/75 hover:text-foreground hover:bg-accent/60'
                  }`}
                >
                  {t.label}
                </button>
              );
            })}
            <div className="relative">
              <Search
                className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground"
                strokeWidth={1.75}
              />
              <Input
                type="search"
                value={ticker}
                onChange={(e) => setTicker(e.target.value)}
                placeholder="Search ticker…"
                className="h-8 w-44 pl-8 text-xs"
              />
            </div>
          </div>
        </div>

        {/* Grid */}
        <div className="flex-1 overflow-auto">
          {!lastRefreshed && !loading && (
            <div className="mb-4 flex items-center gap-2.5 rounded-xl border border-warning/30 bg-warning/10 px-3.5 py-2.5 text-xs text-warning">
              <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={2} />
              <span>
                Calendar data hasn’t loaded yet. Click Refresh to populate events — an empty grid here
                means the cache is unpopulated, not that there are no events.
              </span>
            </div>
          )}
          {watchlistTickers.length > 0 && (
            <div className="mb-4 max-w-md">
              <EarningsThisWeekWidget events={events} tickers={watchlistTickers} />
            </div>
          )}
          {view === 'day' ? (
            <DayList iso={range.from} events={detailEvents} onAskEvent={handleAskEvent} />
          ) : (
            <div key={view} className="animate-in fade-in duration-200">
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
            <p className="text-xs font-mono text-muted-foreground mt-3">Loading events…</p>
          )}
        </div>
      </div>

      {detailIso && view !== 'day' && (
        <DayDetail
          iso={detailIso}
          events={detailEvents}
          onClose={() => setSelectedDay(null)}
          onAskEvent={handleAskEvent}
        />
      )}
    </div>
  );
}

function DayList({ iso, events, onAskEvent }) {
  return (
    <div className="max-w-2xl mx-auto space-y-2.5">
      <h2 className="text-xs font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-3">
        {new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, DAY_FMT)}
      </h2>
      {events.length === 0 && (
        <div className="surface-card rounded-xl p-8 text-center text-xs text-muted-foreground">
          No events scheduled for this day.
        </div>
      )}
      {events.map((e) => (
        <div key={e.id} className={`rounded-xl border p-3.5 ${eventColorClass(e)}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-mono font-bold uppercase tracking-[0.08em]">
              {e.type}
            </span>
            {e.time && <span className="text-[11px] font-mono opacity-80">{e.time}</span>}
          </div>
          <div className="mt-1 text-sm font-semibold text-foreground">{e.title}</div>
          <div className="mt-1.5 flex items-center justify-between gap-2">
            {e.ticker ? (
              <span className="text-xs font-mono text-muted-foreground">{e.ticker}</span>
            ) : (
              <span />
            )}
            {onAskEvent && (
              <button
                type="button"
                onClick={() => onAskEvent(e)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
              >
                <Sparkles className="h-3 w-3" />
                Ask AI
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function CalendarGrid({ view, cells, grouped, onSelectDay, selectedDay }) {
  const today = isoDate(new Date());
  return (
    <div className="surface-card rounded-xl overflow-hidden">
      <div className="grid grid-cols-7 border-b border-border/80 bg-surface/50">
        {WEEKDAYS.map((d) => (
          <div
            key={d}
            className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
          >
            {d}
          </div>
        ))}
      </div>
      <div
        className={`grid grid-cols-7 gap-px bg-border/60 ${
          view === 'week' ? 'auto-rows-[16rem]' : 'auto-rows-[7.25rem]'
        }`}
      >
        {cells.map((cell) => {
          const dayEvents = grouped[cell.iso] || [];
          const isToday = cell.iso === today;
          const isSelected = cell.iso === selectedDay;
          return (
            <div
              key={cell.iso}
              role="button"
              tabIndex={0}
              onClick={() => onSelectDay(cell.iso)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectDay(cell.iso);
                }
              }}
              className={`flex flex-col text-left bg-card p-1.5 overflow-hidden transition-colors cursor-pointer hover:bg-accent/55 ${
                cell.inMonth ? '' : 'opacity-40'
              } ${isSelected ? 'ring-2 ring-inset ring-primary bg-primary/[0.06]' : ''}`}
            >
              <span
                className={`text-[11px] font-mono tabular-nums mb-1 inline-flex items-center justify-center w-6 h-5 rounded-md ${
                  isToday
                    ? 'font-bold bg-primary text-primary-foreground'
                    : cell.inMonth
                      ? 'text-foreground'
                      : 'text-muted-foreground'
                }`}
              >
                {cell.date.getDate()}
              </span>
              <div className="space-y-0.5 overflow-hidden">
                {dayEvents.slice(0, view === 'week' ? 12 : 3).map((e) => (
                  <EventPill
                    key={e.id}
                    event={e}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      onSelectDay(cell.iso);
                    }}
                  />
                ))}
                {dayEvents.length > (view === 'week' ? 12 : 3) && (
                  <span className="block text-[10px] font-mono text-muted-foreground px-1">
                    +{dayEvents.length - (view === 'week' ? 12 : 3)} more
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

import { useState, useEffect, useRef } from 'react';
import { Plus, Pencil, Maximize2, Minimize2, Trash2, RefreshCw, LayoutGrid, AlignJustify } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogDescription,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import CandlestickChart from '../components/CandlestickChart';
import Fundamentals from '../components/Fundamentals';
import Earnings from '../components/Earnings';
import InsiderTrades from '../components/InsiderTrades';
import ResearchPanel from '../components/ResearchPanel';
import { API_BASE } from '../config';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';
import { selectedClasses } from '../lib/selectedState';
import ConfirmDialog from '../components/ConfirmDialog';

// ---------------------------------------------------------------------------
// Pure helpers (outside component so they don't re-create on render)
// ---------------------------------------------------------------------------

function generateSparkline(symbol, changePct) {
  let seed = 0;
  for (let i = 0; i < symbol.length; i++) seed = (seed * 31 + symbol.charCodeAt(i)) | 0;
  seed = Math.abs(seed) || 1;
  const rng = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const n = 24;
  const drift = (changePct / 100) * 1.4;
  let v = 0.5;
  const pts = [];
  for (let i = 0; i < n; i++) {
    v += (rng() - 0.5) * 0.16 + drift / n;
    pts.push(v);
  }
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const span = (max - min) || 1;
  return pts.map(p => (p - min) / span);
}

function fmtPrice(n) {
  if (n == null) return '—';
  return '$' + n.toFixed(2);
}
function fmtPct(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
}
function fmtSigned(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2);
}

// Semantic chart colors — pulled from CSS vars so they track the active theme.
const UP_COLOR = 'hsl(var(--success))';
const DOWN_COLOR = 'hsl(var(--destructive))';

// ---------------------------------------------------------------------------
// Sparkline SVG
// ---------------------------------------------------------------------------

function Sparkline({ points, dir, w = 64, h = 20 }) {
  if (!points?.length) return null;
  const n = points.length;
  const stepX = w / (n - 1);
  const pad = 2;
  const yy = v => pad + (1 - v) * (h - pad * 2);
  const d = points.map((p, i) =>
    `${i === 0 ? 'M' : 'L'}${(i * stepX).toFixed(1)} ${yy(p).toFixed(1)}`
  ).join(' ');
  const area = `${d} L${w} ${h} L0 ${h} Z`;
  const color = dir >= 0 ? UP_COLOR : DOWN_COLOR;
  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      width={w}
      height={h}
      preserveAspectRatio="none"
      style={{ display: 'block' }}
    >
      <path d={area} fill={color} fillOpacity="0.1" stroke="none" />
      <path d={d} fill="none" stroke={color} strokeWidth="1.4" />
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export default function WatchlistsNew() {
  const [watchlists, setWatchlists] = useState([]);
  const [stocksMap, setStocksMap] = useState({});     // { wlId: [enrichedItem, ...] }
  const [loadingMap, setLoadingMap] = useState({});    // { wlId: bool }
  const [loading, setLoading] = useState(true);

  const [sort, setSort] = useState('mover');           // 'mover' | 'alpha' | 'size'
  const [show, setShow] = useState('all');             // 'all' | 'nonempty'
  const [view, setView] = useState('boards');          // 'boards' | 'compact'

  const [focusedCard, setFocusedCard] = useState(null);    // watchlist id
  const [expandedStock, setExpandedStock] = useState(null); // "wlId:symbol"
  const [activeTab, setActiveTab] = useState('chart');

  const [ohlcvMap, setOhlcvMap] = useState({});        // { symbol: [...] } — lazy 1Y OHLCV
  const [ohlcvLoading, setOhlcvLoading] = useState({}); // { symbol: bool }

  // Lazy per-tab data, keyed by `${symbol}:${tab}` (fundamentals / earnings / insiders).
  const [tabDataMap, setTabDataMap] = useState({});
  const [tabLoadingMap, setTabLoadingMap] = useState({});

  const TAB_ENDPOINTS = { fundamentals: 'fundamentals', earnings: 'earnings', insiders: 'insider-trades' };

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createName, setCreateName] = useState('');
  const [createError, setCreateError] = useState('');

  const [showRenameModal, setShowRenameModal] = useState(null); // watchlist obj
  const [renameName, setRenameName] = useState('');
  const [renameError, setRenameError] = useState('');

  const [addStockWlId, setAddStockWlId] = useState(null); // watchlist id
  const [addSymbol, setAddSymbol] = useState('');
  const [addError, setAddError] = useState('');
  const [addingStock, setAddingStock] = useState(false);

  const [toastMsg, setToastMsg] = useState('');
  const toastTimer = useRef(null);

  const [pendingDeleteWl, setPendingDeleteWl] = useState(null); // watchlist awaiting delete confirm (#116)

  function showToast(msg) {
    setToastMsg(msg);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToastMsg(''), 2200);
  }

  // -------------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------------

  useEffect(() => {
    fetchWatchlists();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Refetch when the agent mutates watchlists out-of-band (e.g. a confirmed
  // pending action). Fixes the stale-view half of GH #19.
  useEffect(() => {
    const onStateChanged = (e) => {
      const resources = e?.detail?.resources;
      if (!Array.isArray(resources) || resources.includes('watchlists')) {
        fetchWatchlists();
      }
    };
    window.addEventListener(STATE_CHANGED_EVENT, onStateChanged);
    return () => window.removeEventListener(STATE_CHANGED_EVENT, onStateChanged);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function fetchWatchlists() {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/watchlists`, { credentials: 'include' });
      if (res.ok) {
        const data = await res.json();
        setWatchlists(data);
        data.forEach(wl => fetchStocksForWatchlist(wl.id));
      }
    } catch (e) {
      console.error('fetchWatchlists', e);
    } finally {
      setLoading(false);
    }
  }

  async function fetchStocksForWatchlist(wlId) {
    setLoadingMap(m => ({ ...m, [wlId]: true }));
    try {
      const itemsRes = await fetch(`${API_BASE}/api/watchlists/${wlId}/items`, { credentials: 'include' });
      if (!itemsRes.ok) return;
      const items = await itemsRes.json();
      const enriched = await Promise.all(
        items.map(async item => {
          try {
            const sRes = await fetch(
              `${API_BASE}/api/securities/${item.symbol}?include=quote,ma200,performance`,
              { credentials: 'include' }
            );
            if (sRes.ok) {
              const d = await sRes.json();
              const cp = d.quote?.change_percent ?? 0;
              return { ...item, ...d, spark: generateSparkline(item.symbol, cp) };
            }
          } catch { /* market data unavailable */ }
          return { ...item, spark: generateSparkline(item.symbol, 0) };
        })
      );
      setStocksMap(m => ({ ...m, [wlId]: enriched }));
    } finally {
      setLoadingMap(m => ({ ...m, [wlId]: false }));
    }
  }

  // -------------------------------------------------------------------------
  // Aggregates + sorting
  // -------------------------------------------------------------------------

  function agg(stocks) {
    if (!stocks?.length) return { day: 0, above: 0, top: null, bottom: null };
    let day = 0, above = 0;
    let top = stocks[0], bottom = stocks[0];
    stocks.forEach(s => {
      const cp = s.quote?.change_percent ?? 0;
      day += cp;
      if (s.ma_200 && s.quote?.price > s.ma_200) above++;
      if (cp > (top.quote?.change_percent ?? 0)) top = s;
      if (cp < (bottom.quote?.change_percent ?? 0)) bottom = s;
    });
    return { day: day / stocks.length, above, top, bottom };
  }

  function sortedWatchlists() {
    let wls = watchlists.slice();
    if (show === 'nonempty') {
      wls = wls.filter(w => (stocksMap[w.id]?.length ?? w.items_count ?? 0) > 0);
    }
    if (sort === 'alpha') {
      wls.sort((a, b) => a.name.localeCompare(b.name));
    } else if (sort === 'size') {
      wls.sort((a, b) =>
        (stocksMap[b.id]?.length ?? b.items_count ?? 0) -
        (stocksMap[a.id]?.length ?? a.items_count ?? 0)
      );
    } else {
      wls.sort((a, b) => agg(stocksMap[b.id]).day - agg(stocksMap[a.id]).day);
    }
    return wls;
  }

  // -------------------------------------------------------------------------
  // Actions
  // -------------------------------------------------------------------------

  function toggleFocus(wlId) {
    if (focusedCard === wlId && !expandedStock?.startsWith(wlId + ':')) {
      setFocusedCard(null);
    } else {
      setFocusedCard(wlId);
      setExpandedStock(null);
    }
  }

  function toggleStock(wlId, symbol) {
    const key = `${wlId}:${symbol}`;
    if (expandedStock === key) {
      setExpandedStock(null);
    } else {
      setExpandedStock(key);
      setFocusedCard(wlId);
      setActiveTab('chart');
      fetchOhlcv(symbol);
    }
  }

  // Lazily fetch 1-year OHLCV the first time a stock is expanded; cached by symbol.
  async function fetchOhlcv(symbol) {
    if (ohlcvMap[symbol] || ohlcvLoading[symbol]) return;
    setOhlcvLoading(m => ({ ...m, [symbol]: true }));
    try {
      const res = await fetch(
        `${API_BASE}/api/securities/${symbol}?include=ohlcv`,
        { credentials: 'include' }
      );
      if (res.ok) {
        const d = await res.json();
        setOhlcvMap(m => ({ ...m, [symbol]: d.ohlcv || [] }));
      }
    } catch { /* chart data unavailable */ }
    finally {
      setOhlcvLoading(m => ({ ...m, [symbol]: false }));
    }
  }

  // Lazily fetch a data tab (fundamentals / earnings / insiders); cached by symbol+tab.
  async function fetchTabData(symbol, tab) {
    const endpoint = TAB_ENDPOINTS[tab];
    if (!endpoint) return;
    const key = `${symbol}:${tab}`;
    if (tabDataMap[key] !== undefined || tabLoadingMap[key]) return;
    setTabLoadingMap(m => ({ ...m, [key]: true }));
    try {
      const res = await fetch(
        `${API_BASE}/api/securities/${symbol}/${endpoint}`,
        { credentials: 'include' }
      );
      if (res.ok) {
        const d = await res.json();
        setTabDataMap(m => ({ ...m, [key]: d ?? null }));
      } else {
        setTabDataMap(m => ({ ...m, [key]: null }));
      }
    } catch {
      setTabDataMap(m => ({ ...m, [key]: null }));
    } finally {
      setTabLoadingMap(m => ({ ...m, [key]: false }));
    }
  }

  // Delete runs only after the shared confirm dialog resolves (#116, finding 22).
  async function handleDeleteWatchlist(wl) {
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${wl.id}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (res.ok) {
        setWatchlists(w => w.filter(x => x.id !== wl.id));
        setStocksMap(m => { const n = { ...m }; delete n[wl.id]; return n; });
        if (focusedCard === wl.id) setFocusedCard(null);
        if (expandedStock?.startsWith(wl.id + ':')) setExpandedStock(null);
        showToast(`Deleted "${wl.name}"`);
      } else {
        const body = await res.json().catch(() => ({}));
        showToast(body.detail || 'Delete failed');
      }
    } catch {
      showToast('Delete failed — check connection');
    }
  }

  async function handleCreate(e) {
    e.preventDefault();
    setCreateError('');
    try {
      const res = await fetch(`${API_BASE}/api/watchlists`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ name: createName.trim() }),
      });
      if (res.ok) {
        const created = await res.json();
        setWatchlists(w => [...w, created]);
        setStocksMap(m => ({ ...m, [created.id]: [] }));
        setShowCreateModal(false);
        setCreateName('');
        showToast(`Created "${created.name}"`);
      } else {
        const body = await res.json().catch(() => ({}));
        setCreateError(body.detail || 'Create failed');
      }
    } catch {
      setCreateError('Create failed');
    }
  }

  async function handleRename(e) {
    e.preventDefault();
    if (!showRenameModal) return;
    setRenameError('');
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${showRenameModal.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ name: renameName.trim() }),
      });
      if (res.ok) {
        const updated = await res.json();
        setWatchlists(w => w.map(x => x.id === updated.id ? updated : x));
        setShowRenameModal(null);
        showToast(`Renamed to "${updated.name}"`);
      } else {
        const body = await res.json().catch(() => ({}));
        setRenameError(body.detail || 'Rename failed');
      }
    } catch {
      setRenameError('Rename failed');
    }
  }

  async function handleAddStock(e) {
    e.preventDefault();
    if (!addStockWlId) return;
    setAddError('');
    setAddingStock(true);
    const sym = addSymbol.trim().toUpperCase();
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${addStockWlId}/items`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ symbol: sym }),
      });
      if (res.ok) {
        const newItem = await res.json();
        // Fetch quote for the new stock
        let enriched = { ...newItem, spark: generateSparkline(sym, 0) };
        try {
          const sRes = await fetch(
            `${API_BASE}/api/securities/${sym}?include=quote,ma200,performance`,
            { credentials: 'include' }
          );
          if (sRes.ok) {
            const d = await sRes.json();
            const cp = d.quote?.change_percent ?? 0;
            enriched = { ...newItem, ...d, spark: generateSparkline(sym, cp) };
          }
        } catch { /* market data unavailable */ }
        setStocksMap(m => ({
          ...m,
          [addStockWlId]: [...(m[addStockWlId] || []), enriched],
        }));
        setWatchlists(w => w.map(x =>
          x.id === addStockWlId ? { ...x, items_count: (x.items_count || 0) + 1 } : x
        ));
        setAddStockWlId(null);
        setAddSymbol('');
        showToast(`Added ${sym}`);
      } else {
        const body = await res.json().catch(() => ({}));
        setAddError(body.detail || 'Add failed');
      }
    } catch {
      setAddError('Add failed');
    } finally {
      setAddingStock(false);
    }
  }

  async function handleRemoveStock(wlId, itemId, symbol) {
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${wlId}/items/${itemId}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (res.ok) {
        setStocksMap(m => ({
          ...m,
          [wlId]: (m[wlId] || []).filter(s => s.id !== itemId),
        }));
        if (expandedStock === `${wlId}:${symbol}`) setExpandedStock(null);
        showToast(`Removed ${symbol}`);
      }
    } catch { /* ignore */ }
  }

  // -------------------------------------------------------------------------
  // Render helpers
  // -------------------------------------------------------------------------

  const compact = view === 'compact';
  const perCard = compact ? 6 : 4;

  function renderStockZone(wlId, s) {
    const up = (s.quote?.change ?? 0) >= 0;
    const aboveMA = s.ma_200 && s.quote?.price > s.ma_200;
    const perf = s.performance;
    return (
      <div key={`zone-${s.symbol}`} className="px-3.5 py-3.5 bg-muted/40 border-b border-border">
        {/* Header */}
        <div className="flex items-start gap-3 mb-3 flex-wrap">
          <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
            <span className="font-mono font-bold text-[17px]">
              {s.symbol}
            </span>
            <span className="text-[13px] text-muted-foreground">{s.name}</span>
            {s.ma_200 && (
              <span className={`text-[11px] font-medium px-2 py-0.5 rounded-full ${
                aboveMA ? 'bg-success/15 text-success' : 'bg-warning/15 text-warning'
              }`}>
                {aboveMA ? '↑ Above' : '↓ Below'} MA200 {fmtPrice(s.ma_200)}
              </span>
            )}
          </div>
          <div className="flex items-baseline gap-2">
            <span className="font-mono font-bold text-[19px]">
              {fmtPrice(s.quote?.price)}
            </span>
            <span className={`text-xs font-mono ${up ? 'text-success' : 'text-destructive'}`}>
              {fmtSigned(s.quote?.change)} ({fmtPct(s.quote?.change_percent)})
            </span>
          </div>
          <div className="ml-auto flex gap-1.5 items-center">
            <button
              onClick={() => handleRemoveStock(wlId, s.id, s.symbol)}
              className="h-6 px-2.5 text-[11px] rounded-md border border-border text-muted-foreground hover:bg-destructive/10 hover:text-destructive hover:border-destructive/30 transition-colors"
            >
              Remove
            </button>
            <button
              onClick={e => { e.stopPropagation(); toggleStock(wlId, s.symbol); }}
              className="h-6 px-2.5 text-[11px] rounded-md border border-border text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
            >
              Close
            </button>
          </div>
        </div>

        {/* Performance tiles */}
        {perf && (
          <div className="flex gap-1 flex-wrap mb-3">
            {[
              ['1D', perf.one_day_return],
              ['1W', perf.one_week_return],
              ['1M', perf.one_month_return],
              ['3M', perf.three_month_return],
              ['YTD', perf.ytd_return],
              ['1Y', perf.one_year_return],
            ].map(([label, val]) =>
              val != null ? (
                <span
                  key={label}
                  className={`text-[11px] px-2 py-1.5 rounded flex gap-1.5 items-baseline font-mono ${
                    val >= 0 ? 'bg-success/15 text-success' : 'bg-destructive/15 text-destructive'
                  }`}
                >
                  <span className="text-[9px] font-sans font-semibold uppercase tracking-wider opacity-60">{label}</span>
                  {fmtPct(val)}
                </span>
              ) : null
            )}
          </div>
        )}

        {/* Panel */}
        <div className="bg-card border border-border rounded-lg p-3">
          {/* Tabs */}
          <div className="flex gap-0.5 mb-2.5">
            {['chart', 'fundamentals', 'earnings', 'insiders', 'research'].map(t => (
              <button
                key={t}
                onClick={e => {
                  e.stopPropagation();
                  setActiveTab(t);
                  if (t === 'chart') fetchOhlcv(s.symbol);
                  // research self-fetches inside ResearchPanel
                  else if (t !== 'research') fetchTabData(s.symbol, t);
                }}
                className={`h-[26px] px-3 rounded-md text-[11.5px] font-medium capitalize transition-colors ${
                  activeTab === t
                    ? `${selectedClasses} font-semibold`
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground'
                }`}
              >
                {t.charAt(0).toUpperCase() + t.slice(1)}
              </button>
            ))}
          </div>

          {/* Tab body */}
          {activeTab === 'chart' && (
            <div>
              {ohlcvLoading[s.symbol] && !ohlcvMap[s.symbol] ? (
                <div className="h-[320px] flex items-center justify-center text-[12px] text-muted-foreground animate-pulse">
                  Loading chart…
                </div>
              ) : (
                <CandlestickChart symbol={s.symbol} ohlcv={ohlcvMap[s.symbol] || []} />
              )}
            </div>
          )}
          {activeTab === 'research' && <ResearchPanel symbol={s.symbol} />}
          {activeTab !== 'chart' && activeTab !== 'research' && (() => {
            const key = `${s.symbol}:${activeTab}`;
            if (tabLoadingMap[key] && tabDataMap[key] === undefined) {
              return (
                <div className="flex items-center justify-center h-32 text-[12px] text-muted-foreground animate-pulse">
                  Loading {activeTab}…
                </div>
              );
            }
            const data = tabDataMap[key];
            if (data == null) {
              return (
                <p className="text-[12px] text-muted-foreground italic py-4 text-center">
                  No {activeTab} data available
                </p>
              );
            }
            if (activeTab === 'fundamentals') return <Fundamentals data={data} />;
            if (activeTab === 'earnings') return <Earnings data={data} symbol={s.symbol} />;
            if (activeTab === 'insiders') return <InsiderTrades data={data} />;
            return null;
          })()}
        </div>
      </div>
    );
  }

  function renderCard(wl, focused) {
    const stocks = stocksMap[wl.id] ?? [];
    const isLoading = loadingMap[wl.id];
    const a = agg(stocks);
    const stocksSorted = [...stocks].sort(
      (a, b) => (b.quote?.change_percent ?? 0) - (a.quote?.change_percent ?? 0)
    );
    const limit = focused ? stocksSorted.length : perCard;
    const shown = stocksSorted.slice(0, limit);
    const hidden = stocksSorted.length - shown.length;
    const expSym = expandedStock?.startsWith(wl.id + ':')
      ? expandedStock.split(':')[1]
      : null;
    const expStock = expSym ? stocks.find(s => s.symbol === expSym) : null;

    return (
      <div
        key={wl.id}
        className={`bg-card border rounded-lg overflow-hidden flex flex-col shadow-sm transition-shadow group/card ${
          focused
            ? 'border-primary shadow-[0_0_0_3px_hsl(var(--primary)/0.12),0_6px_20px_-6px_rgba(0,0,0,.18)]'
            : 'border-border hover:shadow-md'
        }`}
      >
        {/* Card head */}
        <div className={`flex items-start gap-2 border-b border-border ${compact ? 'px-3.5 py-2.5' : 'px-3.5 py-3'}`}>
          <div className="flex-1 min-w-0">
            <h3 className="text-sm font-semibold tracking-tight flex items-center gap-2 flex-wrap">
              {wl.name}
              {stocks.length > 0 && a.day !== 0 && (
                <span
                  className={`text-[10px] px-1.5 py-0.5 rounded-full font-mono ${
                    a.day >= 0 ? 'bg-success/15 text-success' : 'bg-destructive/15 text-destructive'
                  }`}
                >
                  {fmtPct(a.day)}
                </span>
              )}
            </h3>
            <div className="text-[11px] text-muted-foreground mt-0.5 flex items-center gap-1.5 flex-wrap">
              {stocks.length > 0 ? (
                <>
                  {stocks.length} stock{stocks.length !== 1 ? 's' : ''}
                  <span className="w-1 h-1 rounded-full bg-muted-foreground/40 inline-block" />
                  {a.above} above MA200
                </>
              ) : (
                isLoading ? 'Loading…' : 'Empty'
              )}
              <span className="w-1 h-1 rounded-full bg-muted-foreground/40 inline-block" />
              {new Date(wl.created_at).toLocaleDateString()}
            </div>
          </div>

          {/* Aggregate mover */}
          {stocks.length > 0 && (a.top || a.bottom) && (
            <div className="flex flex-col items-end gap-0.5 text-right flex-shrink-0">
              <span className="text-[9px] uppercase tracking-widest text-muted-foreground font-semibold leading-none">
                {a.day >= 0 ? 'Top' : 'Bottom'}
              </span>
              <span
                className={`text-[11.5px] font-semibold leading-none font-mono ${
                  a.day >= 0 ? 'text-success' : 'text-destructive'
                }`}
              >
                {(a.day >= 0 ? a.top : a.bottom)?.symbol}{' '}
                {fmtPct((a.day >= 0 ? a.top : a.bottom)?.quote?.change_percent)}
              </span>
            </div>
          )}

          {/* Action buttons — appear on card hover */}
          <div className="flex gap-0.5 items-center opacity-0 group-hover/card:opacity-100 transition-opacity ml-0.5">
            <button
              onClick={e => { e.stopPropagation(); setAddStockWlId(wl.id); }}
              title="Add stock"
              className="w-7 h-7 rounded-md flex items-center justify-center text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
            >
              <Plus size={13} />
            </button>
            <button
              onClick={e => { e.stopPropagation(); setShowRenameModal(wl); setRenameName(wl.name); }}
              title="Rename"
              className="w-7 h-7 rounded-md flex items-center justify-center text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
            >
              <Pencil size={13} />
            </button>
            <button
              onClick={e => { e.stopPropagation(); toggleFocus(wl.id); }}
              title={focused ? 'Collapse' : 'Expand'}
              className="w-7 h-7 rounded-md flex items-center justify-center text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
            >
              {focused ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
            </button>
            <button
              onClick={e => { e.stopPropagation(); setPendingDeleteWl(wl); }}
              title="Delete"
              className="w-7 h-7 rounded-md flex items-center justify-center text-muted-foreground hover:bg-destructive/10 hover:text-destructive transition-colors"
            >
              <Trash2 size={13} />
            </button>
          </div>
        </div>

        {/* Stock list */}
        {stocks.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2 py-8 text-muted-foreground">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"
              className="w-6 h-6 opacity-25">
              <path d="M3 3v18h18"/><polyline points="7 14 11 9 14 12 19 6"/>
            </svg>
            <span className="text-xs">No stocks yet</span>
            <button
              onClick={() => setAddStockWlId(wl.id)}
              className="h-6 px-3 text-[11px] font-medium rounded-full bg-primary/15 text-primary hover:bg-primary/25 transition-colors"
            >
              Add a ticker
            </button>
          </div>
        ) : (
          <div>
            {shown.map(s => {
              const isExpanded = expSym === s.symbol;
              const up = (s.quote?.change ?? 0) >= 0;
              const cp = s.quote?.change_percent ?? 0;
              return (
                <div key={s.symbol}>
                  {/* Stock row */}
                  <div
                    style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.5fr) 64px minmax(0,1fr) 70px', gap: 10 }}
                    className={`items-center px-3.5 border-b border-border last:border-0 cursor-pointer transition-colors select-none ${
                      compact ? 'py-1.5' : 'py-[9px]'
                    } ${isExpanded ? 'bg-primary/10' : 'hover:bg-accent'}`}
                    onClick={() => toggleStock(wl.id, s.symbol)}
                  >
                    {/* Ticker + Name */}
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-semibold text-[12.5px] font-mono">
                        {s.symbol}
                      </span>
                      {!compact && (
                        <span className="text-[11px] text-muted-foreground truncate">{s.name}</span>
                      )}
                    </div>
                    {/* Sparkline */}
                    <div className="flex justify-center">
                      <Sparkline
                        points={s.spark}
                        dir={cp}
                        w={compact ? 48 : 64}
                        h={20}
                      />
                    </div>
                    {/* Price + abs change */}
                    <div className="flex flex-col items-end gap-0.5">
                      <span className="font-semibold text-[12.5px] font-mono">
                        {fmtPrice(s.quote?.price)}
                      </span>
                      <span
                        className={`text-[10.5px] font-mono ${up ? 'text-success' : 'text-destructive'}`}
                      >
                        {fmtSigned(s.quote?.change)} · {Math.abs(cp).toFixed(2)}%
                      </span>
                    </div>
                    {/* Change chip */}
                    <span
                      className={`text-[11px] px-1.5 py-1 rounded-full text-center justify-self-end font-mono ${
                        cp >= 0 ? 'bg-success/15 text-success' : 'bg-destructive/15 text-destructive'
                      }`}
                      style={{ minWidth: 56 }}
                    >
                      {fmtPct(cp)}
                    </span>
                  </div>

                  {/* Expanded zone — P3 (#114): ease it open (180ms) instead of
                      snapping the row taller. Heavy chart/tab content stays
                      unmounted until expanded, so animate the entry only. */}
                  {isExpanded && expStock && (
                    <div className="overflow-hidden animate-in fade-in slide-in-from-top-2 duration-[180ms] ease-[cubic-bezier(0.4,0,0.2,1)]">
                      {renderStockZone(wl.id, expStock)}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Card footer */}
        {stocks.length > 0 && (
          <div className="px-3.5 py-2 border-t border-border bg-muted/30 flex items-center gap-2">
            <span className="text-[11px] text-muted-foreground flex-1">
              {hidden > 0
                ? `+${hidden} more`
                : `All ${stocks.length} stock${stocks.length !== 1 ? 's' : ''} shown`}
            </span>
            <button
              onClick={e => { e.stopPropagation(); toggleFocus(wl.id); }}
              className="text-[11px] text-muted-foreground hover:text-foreground px-2 py-0.5 rounded hover:bg-accent transition-colors"
            >
              {focused ? 'Collapse' : 'Expand'}
            </button>
          </div>
        )}
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // New watchlist tile
  // -------------------------------------------------------------------------

  function NewWatchlistTile() {
    return (
      <div
        onClick={() => setShowCreateModal(true)}
        className="border-2 border-dashed border-border bg-muted/30 rounded-lg flex flex-col items-center justify-center gap-1.5 px-4 py-8 cursor-pointer text-muted-foreground hover:border-primary hover:text-primary hover:bg-accent transition-all min-h-[120px]"
      >
        <Plus size={18} strokeWidth={1.75} />
        <span className="text-xs font-semibold">New watchlist</span>
        <span className="text-[11px] text-muted-foreground">Group by sector, theme, or thesis</span>
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // Main render
  // -------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="p-6">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2, 3, 4].map(i => (
            <div key={i} className="bg-card border border-border rounded-lg p-4 h-48 animate-pulse">
              <div className="h-4 w-32 bg-muted rounded mb-2" />
              <div className="h-3 w-20 bg-muted rounded" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  const sorted = sortedWatchlists();
  const focusedWls = sorted.filter(w =>
    focusedCard === w.id || expandedStock?.startsWith(w.id + ':')
  );
  const restWls = sorted.filter(w => !focusedWls.includes(w));
  const hasFocus = focusedWls.length > 0;

  const sortLabels = { mover: 'Day mover ↓', alpha: 'A → Z', size: 'Size ↓' };
  const nextSort = { mover: 'alpha', alpha: 'size', size: 'mover' };

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="p-5 pb-16">
        {/* Page header */}
        <div className="flex items-end gap-6 mb-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight mb-1">Watchlists</h1>
            <p className="text-xs text-muted-foreground">
              {watchlists.length} list{watchlists.length !== 1 ? 's' : ''} ·{' '}
              {Object.values(stocksMap).reduce((n, s) => n + s.length, 0)} stocks tracked
            </p>
          </div>
        </div>

        {/* Controls */}
        <div className="flex items-center gap-2 mb-4">
          {/* Density toggle */}
          <div className="flex bg-card border border-border rounded-lg p-0.5 gap-0.5">
            <button
              onClick={() => setView('boards')}
              className={`h-7 px-3 rounded-md text-[11.5px] font-medium flex items-center gap-1.5 transition-colors ${
                view === 'boards'
                  ? `${selectedClasses} font-semibold`
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <LayoutGrid size={12} />Boards
            </button>
            <button
              onClick={() => setView('compact')}
              className={`h-7 px-3 rounded-md text-[11.5px] font-medium flex items-center gap-1.5 transition-colors ${
                view === 'compact'
                  ? `${selectedClasses} font-semibold`
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <AlignJustify size={12} />Compact
            </button>
          </div>

          <div className="flex-1" />

          {/* Refresh */}
          <button
            onClick={async () => {
              // P3 (#114): don't clear the map — that unmounts every row and
              // flashes an empty table. Refetch in place; fetchStocksForWatchlist
              // swaps each list's rows only once its fresh data arrives.
              watchlists.forEach(wl => fetchStocksForWatchlist(wl.id));
              showToast('Refreshing quotes…');
            }}
            className="h-[30px] px-3 border border-border rounded-lg bg-card text-[11.5px] text-muted-foreground flex items-center gap-1.5 hover:text-foreground hover:border-input transition-colors"
          >
            <RefreshCw size={11} />Refresh
          </button>

          {/* Sort cycle */}
          <button
            onClick={() => setSort(s => nextSort[s])}
            className="h-[30px] px-3 border border-border rounded-lg bg-card text-[11.5px] text-muted-foreground flex items-center gap-1.5 hover:text-foreground hover:border-input transition-colors"
          >
            Sort: {sortLabels[sort]}
          </button>

          {/* Show filter */}
          <button
            onClick={() => setShow(s => s === 'all' ? 'nonempty' : 'all')}
            className="h-[30px] px-3 border border-border rounded-lg bg-card text-[11.5px] text-muted-foreground flex items-center gap-1.5 hover:text-foreground hover:border-input transition-colors"
          >
            Show: {show === 'all' ? 'All lists' : 'Non-empty'}
          </button>

          {/* New watchlist button */}
          <button
            onClick={() => setShowCreateModal(true)}
            className="h-8 px-3 rounded-md text-[12px] font-medium flex items-center gap-1.5 bg-primary text-primary-foreground hover:bg-primary/90 transition-colors shadow-sm"
          >
            <Plus size={14} />New watchlist
          </button>
        </div>

        {/* Grid */}
        {watchlists.length === 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <NewWatchlistTile />
          </div>
        ) : (
          <div className={`grid gap-4 items-start ${hasFocus ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'}`}>
            {focusedWls.map(wl => renderCard(wl, true))}
            {hasFocus ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-start">
                {restWls.map(wl => renderCard(wl, false))}
                <NewWatchlistTile />
              </div>
            ) : (
              <>
                {restWls.map(wl => renderCard(wl, false))}
                <NewWatchlistTile />
              </>
            )}
          </div>
        )}
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* Create modal                                                         */}
      {/* ------------------------------------------------------------------ */}
      <Dialog open={showCreateModal} onOpenChange={open => {
        setShowCreateModal(open);
        if (!open) { setCreateName(''); setCreateError(''); }
      }}>
        <DialogContent>
          <form onSubmit={handleCreate}>
            <DialogHeader>
              <DialogTitle>Create Watchlist</DialogTitle>
              <DialogDescription>Create a new watchlist to organize your favorite stocks.</DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[11px] font-semibold tracking-wide uppercase block mb-1.5 text-muted-foreground">
                Watchlist Name
              </label>
              <Input
                value={createName}
                onChange={e => setCreateName(e.target.value)}
                placeholder="e.g., Tech Stocks"
                required
                maxLength={50}
                autoFocus
              />
              {createError && (
                <p className="text-xs text-destructive mt-1.5">{createError}</p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline"
                onClick={() => { setShowCreateModal(false); setCreateName(''); setCreateError(''); }}>
                Cancel
              </Button>
              <Button type="submit">Create</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* ------------------------------------------------------------------ */}
      {/* Rename modal                                                         */}
      {/* ------------------------------------------------------------------ */}
      <Dialog open={!!showRenameModal} onOpenChange={open => {
        if (!open) { setShowRenameModal(null); setRenameName(''); setRenameError(''); }
      }}>
        <DialogContent>
          <form onSubmit={handleRename}>
            <DialogHeader>
              <DialogTitle>Rename Watchlist</DialogTitle>
              <DialogDescription>Enter a new name for &quot;{showRenameModal?.name}&quot;.</DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[11px] font-semibold tracking-wide uppercase block mb-1.5 text-muted-foreground">
                New Name
              </label>
              <Input
                value={renameName}
                onChange={e => setRenameName(e.target.value)}
                required
                maxLength={50}
                autoFocus
              />
              {renameError && (
                <p className="text-xs text-destructive mt-1.5">{renameError}</p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline"
                onClick={() => { setShowRenameModal(null); setRenameName(''); setRenameError(''); }}>
                Cancel
              </Button>
              <Button type="submit">Rename</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* ------------------------------------------------------------------ */}
      {/* Add stock modal                                                       */}
      {/* ------------------------------------------------------------------ */}
      <Dialog open={!!addStockWlId} onOpenChange={open => {
        if (!open) { setAddStockWlId(null); setAddSymbol(''); setAddError(''); }
      }}>
        <DialogContent>
          <form onSubmit={handleAddStock}>
            <DialogHeader>
              <DialogTitle>Add Stock</DialogTitle>
              <DialogDescription>
                Enter a valid stock ticker to add to{' '}
                <strong>{watchlists.find(w => w.id === addStockWlId)?.name}</strong>.
              </DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[11px] font-semibold tracking-wide uppercase block mb-1.5 text-muted-foreground">
                Ticker Symbol
              </label>
              <Input
                value={addSymbol}
                onChange={e => setAddSymbol(e.target.value)}
                placeholder="e.g., AAPL, MSFT"
                required
                maxLength={20}
                autoFocus
                className="font-mono"
                style={{ textTransform: 'uppercase' }}
              />
              {addError && (
                <p className="text-xs text-destructive mt-1.5">{addError}</p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline"
                onClick={() => { setAddStockWlId(null); setAddSymbol(''); setAddError(''); }}>
                Cancel
              </Button>
              <Button type="submit" disabled={addingStock}>
                {addingStock ? 'Adding…' : 'Add'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* ------------------------------------------------------------------ */}
      {/* Toast                                                                */}
      {/* ------------------------------------------------------------------ */}
      {toastMsg && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-foreground text-background text-[12.5px] font-medium px-4 py-2.5 rounded-lg shadow-xl z-50 pointer-events-none whitespace-nowrap">
          {toastMsg}
        </div>
      )}

      <ConfirmDialog
        open={pendingDeleteWl !== null}
        onOpenChange={(o) => !o && setPendingDeleteWl(null)}
        title="Delete watchlist?"
        description={pendingDeleteWl ? `"${pendingDeleteWl.name}" and its tickers will be removed. This can't be undone.` : ''}
        onConfirm={() => handleDeleteWatchlist(pendingDeleteWl)}
      />
    </div>
  );
}

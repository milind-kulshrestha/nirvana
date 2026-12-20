import { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import {
  Plus,
  Pencil,
  Trash2,
  RefreshCw,
  LayoutGrid,
  Columns2,
  Search,
  X,
  ArrowUpDown,
  Sparkles,
} from 'lucide-react';
import { API_BASE } from '../config';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';
import { selectedClasses } from '../lib/selectedState';
import { generateSparkline } from '../components/watchlists/sparklineUtils';
import MarketPulseStrip from '../components/watchlists/MarketPulseStrip';
import StockInspector from '../components/watchlists/StockInspector';
import TickerTapePane from '../components/watchlists/TickerTapePane';
import WatchlistBoardsView from '../components/watchlists/WatchlistBoardsView';
import WatchlistModals from '../components/watchlists/WatchlistModals';

// ---------------------------------------------------------------------------
// Formatting helpers
// ---------------------------------------------------------------------------

function fmtPct(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
}

const TAB_ENDPOINTS = {
  fundamentals: 'fundamentals',
  earnings: 'earnings',
  insiders: 'insider-trades',
};

const SORT_OPTIONS = [
  { key: 'mover_desc', label: 'Top Movers' },
  { key: 'mover_asc', label: 'Laggards' },
  { key: 'alpha', label: 'Ticker A–Z' },
  { key: 'price', label: 'Price ↓' },
];

// ---------------------------------------------------------------------------
// Main Component — Watchlists Split-Pane Command Deck
// ---------------------------------------------------------------------------

export default function Watchlists() {
  const [watchlists, setWatchlists] = useState([]);
  const [stocksMap, setStocksMap] = useState({});       // { wlId: [enrichedItem, ...] }
  const [loadingMap, setLoadingMap] = useState({});     // { wlId: bool }
  const [loading, setLoading] = useState(true);

  // Navigation & view state
  const [mode, setMode] = useState('deck');             // 'deck' | 'boards'
  const [activeWlId, setActiveWlId] = useState('all');  // 'all' | watchlist.id
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('mover_desc');

  // Active inspected stock ("wlId:symbol")
  const [selectedKey, setSelectedKey] = useState(null);
  const [activeTab, setActiveTab] = useState('chart');

  // Lazy chart + analytical tab caches
  const [ohlcvMap, setOhlcvMap] = useState({});
  const [ohlcvLoading, setOhlcvLoading] = useState({});
  const [tabDataMap, setTabDataMap] = useState({});
  const [tabLoadingMap, setTabLoadingMap] = useState({});

  // Inline quick-add bar (Deck mode)
  const [quickSymbol, setQuickSymbol] = useState('');
  const [quickAdding, setQuickAdding] = useState(false);
  const [quickError, setQuickError] = useState('');

  // Modals
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createName, setCreateName] = useState('');
  const [createError, setCreateError] = useState('');

  const [showRenameModal, setShowRenameModal] = useState(null);
  const [renameName, setRenameName] = useState('');
  const [renameError, setRenameError] = useState('');

  const [addStockWlId, setAddStockWlId] = useState(null);
  const [addSymbol, setAddSymbol] = useState('');
  const [addError, setAddError] = useState('');
  const [addingStock, setAddingStock] = useState(false);

  const [pendingDeleteWl, setPendingDeleteWl] = useState(null);

  const [toastMsg, setToastMsg] = useState('');
  const toastTimer = useRef(null);
  const searchInputRef = useRef(null);

  function showToast(msg) {
    setToastMsg(msg);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToastMsg(''), 2200);
  }

  // -------------------------------------------------------------------------
  // Data loading
  // -------------------------------------------------------------------------

  const fetchStocksForWatchlist = useCallback(async (wlId) => {
    setLoadingMap((m) => ({ ...m, [wlId]: true }));
    try {
      const itemsRes = await fetch(`${API_BASE}/api/watchlists/${wlId}/items`, {
        credentials: 'include',
      });
      if (!itemsRes.ok) return;
      const items = await itemsRes.json();
      const enriched = await Promise.all(
        items.map(async (item) => {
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
          } catch {
            /* market data unavailable */
          }
          return { ...item, spark: generateSparkline(item.symbol, 0) };
        })
      );
      setStocksMap((m) => ({ ...m, [wlId]: enriched }));
    } finally {
      setLoadingMap((m) => ({ ...m, [wlId]: false }));
    }
  }, []);

  const fetchWatchlists = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/watchlists`, { credentials: 'include' });
      if (res.ok) {
        const data = await res.json();
        setWatchlists(data);
        data.forEach((wl) => fetchStocksForWatchlist(wl.id));
      }
    } catch (e) {
      console.error('fetchWatchlists', e);
    } finally {
      setLoading(false);
    }
  }, [fetchStocksForWatchlist]);

  useEffect(() => {
    fetchWatchlists();
  }, [fetchWatchlists]);

  // Refetch when the agent mutates watchlists out-of-band.
  useEffect(() => {
    const onStateChanged = (e) => {
      const resources = e?.detail?.resources;
      if (!Array.isArray(resources) || resources.includes('watchlists')) {
        fetchWatchlists();
      }
    };
    window.addEventListener(STATE_CHANGED_EVENT, onStateChanged);
    return () => window.removeEventListener(STATE_CHANGED_EVENT, onStateChanged);
  }, [fetchWatchlists]);

  const fetchOhlcv = useCallback(async (symbol) => {
    if (!symbol) return;
    setOhlcvLoading((prev) => {
      if (prev[symbol]) return prev;
      return { ...prev, [symbol]: true };
    });
    try {
      const res = await fetch(`${API_BASE}/api/securities/${symbol}?include=ohlcv`, {
        credentials: 'include',
      });
      if (res.ok) {
        const d = await res.json();
        setOhlcvMap((m) => ({ ...m, [symbol]: d.ohlcv || [] }));
      }
    } catch {
      /* chart data unavailable */
    } finally {
      setOhlcvLoading((m) => ({ ...m, [symbol]: false }));
    }
  }, []);

  const fetchTabData = useCallback(async (symbol, tab) => {
    const endpoint = TAB_ENDPOINTS[tab];
    if (!endpoint || !symbol) return;
    const key = `${symbol}:${tab}`;
    setTabLoadingMap((prev) => {
      if (prev[key]) return prev;
      return { ...prev, [key]: true };
    });
    try {
      const res = await fetch(`${API_BASE}/api/securities/${symbol}/${endpoint}`, {
        credentials: 'include',
      });
      if (res.ok) {
        const d = await res.json();
        setTabDataMap((m) => ({ ...m, [key]: d ?? null }));
      } else {
        setTabDataMap((m) => ({ ...m, [key]: null }));
      }
    } catch {
      setTabDataMap((m) => ({ ...m, [key]: null }));
    } finally {
      setTabLoadingMap((m) => ({ ...m, [key]: false }));
    }
  }, []);

  // -------------------------------------------------------------------------
  // Derived collections (scoped to active watchlist + search + sort)
  // -------------------------------------------------------------------------

  const wlNameById = useMemo(
    () => Object.fromEntries(watchlists.map((w) => [w.id, w.name])),
    [watchlists]
  );

  // Scoped stocks before search filtering (for MarketPulseStrip telemetry)
  const scopedStocks = useMemo(() => {
    if (activeWlId === 'all') {
      const seen = new Set();
      const all = [];
      watchlists.forEach((wl) => {
        (stocksMap[wl.id] || []).forEach((s) => {
          // Dedupe by symbol in "All" aggregate so pulse stats aren't double-counted
          if (!seen.has(s.symbol)) {
            seen.add(s.symbol);
            all.push({ ...s, _wlId: wl.id, _wlName: wl.name });
          }
        });
      });
      return all;
    }
    return (stocksMap[activeWlId] || []).map((s) => ({
      ...s,
      _wlId: activeWlId,
      _wlName: wlNameById[activeWlId] || '',
    }));
  }, [activeWlId, watchlists, stocksMap, wlNameById]);

  // Visible sorted & filtered stocks for the left ticker tape
  const visibleStocks = useMemo(() => {
    let list = scopedStocks;
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (s) =>
          s.symbol.toLowerCase().includes(q) ||
          (s.name || '').toLowerCase().includes(q) ||
          (s._wlName || '').toLowerCase().includes(q)
      );
    }
    const copy = [...list];
    if (sortBy === 'mover_desc') {
      copy.sort((a, b) => (b.quote?.change_percent ?? -999) - (a.quote?.change_percent ?? -999));
    } else if (sortBy === 'mover_asc') {
      copy.sort((a, b) => (a.quote?.change_percent ?? 999) - (b.quote?.change_percent ?? 999));
    } else if (sortBy === 'alpha') {
      copy.sort((a, b) => a.symbol.localeCompare(b.symbol));
    } else if (sortBy === 'price') {
      copy.sort((a, b) => (b.quote?.price ?? 0) - (a.quote?.price ?? 0));
    }
    return copy;
  }, [scopedStocks, searchQuery, sortBy]);

  // Resolve currently selected stock object
  const selectedStock = useMemo(() => {
    if (!selectedKey) return null;
    const found = visibleStocks.find((s) => `${s._wlId}:${s.symbol}` === selectedKey);
    if (found) return found;
    // Fallback: search across scopedStocks even if filtered
    return scopedStocks.find((s) => `${s._wlId}:${s.symbol}` === selectedKey) || null;
  }, [selectedKey, visibleStocks, scopedStocks]);

  // Auto-select the top visible stock whenever nothing valid is selected so
  // the Inspector is immediately alive!
  useEffect(() => {
    if (mode !== 'deck') return;
    if (visibleStocks.length === 0) return;
    const valid = visibleStocks.some((s) => `${s._wlId}:${s.symbol}` === selectedKey);
    if (!valid) {
      const first = visibleStocks[0];
      setSelectedKey(`${first._wlId}:${first.symbol}`);
    }
  }, [visibleStocks, selectedKey, mode]);

  // Trigger lazy OHLCV & tab fetches whenever selected stock or active tab changes
  useEffect(() => {
    if (!selectedStock) return;
    const sym = selectedStock.symbol;
    if (activeTab === 'chart' && !ohlcvMap[sym] && !ohlcvLoading[sym]) {
      fetchOhlcv(sym);
    } else if (TAB_ENDPOINTS[activeTab]) {
      const key = `${sym}:${activeTab}`;
      if (tabDataMap[key] === undefined && !tabLoadingMap[key]) {
        fetchTabData(sym, activeTab);
      }
    }
  }, [selectedStock, activeTab, ohlcvMap, ohlcvLoading, tabDataMap, tabLoadingMap, fetchOhlcv, fetchTabData]);

  // Keyboard navigation: ↑/↓ glide through stocks, / focuses search, Esc clears search
  useEffect(() => {
    if (mode !== 'deck') return;
    const onKeyDown = (e) => {
      const tag = document.activeElement?.tagName;
      const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || document.activeElement?.isContentEditable;

      if (e.key === '/' && !isTyping) {
        e.preventDefault();
        searchInputRef.current?.focus();
        return;
      }
      if (e.key === 'Escape' && document.activeElement === searchInputRef.current) {
        setSearchQuery('');
        searchInputRef.current?.blur();
        return;
      }
      if (isTyping || visibleStocks.length === 0) return;

      if (e.key === 'ArrowDown' || e.key === 'j') {
        e.preventDefault();
        const idx = visibleStocks.findIndex((s) => `${s._wlId}:${s.symbol}` === selectedKey);
        const next = visibleStocks[(idx + 1) % visibleStocks.length];
        setSelectedKey(`${next._wlId}:${next.symbol}`);
      } else if (e.key === 'ArrowUp' || e.key === 'k') {
        e.preventDefault();
        const idx = visibleStocks.findIndex((s) => `${s._wlId}:${s.symbol}` === selectedKey);
        const prev = visibleStocks[(idx - 1 + visibleStocks.length) % visibleStocks.length];
        setSelectedKey(`${prev._wlId}:${prev.symbol}`);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mode, visibleStocks, selectedKey]);

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const addStockToWatchlist = async (wlId, rawSymbol) => {
    const sym = rawSymbol.trim().toUpperCase();
    if (!sym || !wlId) return { ok: false, error: 'Enter a ticker symbol' };

    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${wlId}/items`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ symbol: sym }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        return { ok: false, error: body.detail || 'Add failed' };
      }

      const newItem = await res.json();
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
      } catch {
        /* market data unavailable */
      }

      setStocksMap((m) => ({
        ...m,
        [wlId]: [...(m[wlId] || []), enriched],
      }));
      setWatchlists((w) =>
        w.map((x) => (x.id === wlId ? { ...x, items_count: (x.items_count || 0) + 1 } : x))
      );
      setSelectedKey(`${wlId}:${sym}`);
      showToast(`Added ${sym} to ${wlNameById[wlId] || 'watchlist'}`);
      return { ok: true };
    } catch {
      return { ok: false, error: 'Network error — could not add stock' };
    }
  };

  async function handleQuickAdd(e) {
    e.preventDefault();
    setQuickError('');
    const targetWlId = activeWlId === 'all' ? watchlists[0]?.id : activeWlId;
    if (!targetWlId) {
      setShowCreateModal(true);
      return;
    }
    setQuickAdding(true);
    const result = await addStockToWatchlist(targetWlId, quickSymbol);
    setQuickAdding(false);
    if (result.ok) {
      setQuickSymbol('');
    } else {
      setQuickError(result.error);
    }
  }

  async function handleModalAddStock(e) {
    e.preventDefault();
    setAddError('');
    setAddingStock(true);
    const result = await addStockToWatchlist(addStockWlId, addSymbol);
    setAddingStock(false);
    if (result.ok) {
      setAddStockWlId(null);
      setAddSymbol('');
    } else {
      setAddError(result.error);
    }
  }

  async function handleRemoveStock(wlId, itemId, symbol) {
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${wlId}/items/${itemId}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (res.ok) {
        setStocksMap((m) => ({
          ...m,
          [wlId]: (m[wlId] || []).filter((s) => s.id !== itemId),
        }));
        if (selectedKey === `${wlId}:${symbol}`) setSelectedKey(null);
        showToast(`Removed ${symbol}`);
      }
    } catch {
      /* ignore */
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
        setWatchlists((w) => [...w, created]);
        setStocksMap((m) => ({ ...m, [created.id]: [] }));
        setActiveWlId(created.id);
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
        setWatchlists((w) => w.map((x) => (x.id === updated.id ? updated : x)));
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

  async function handleDeleteWatchlist(wl) {
    try {
      const res = await fetch(`${API_BASE}/api/watchlists/${wl.id}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (res.ok) {
        setWatchlists((w) => w.filter((x) => x.id !== wl.id));
        setStocksMap((m) => {
          const n = { ...m };
          delete n[wl.id];
          return n;
        });
        if (activeWlId === wl.id) setActiveWlId('all');
        if (selectedKey?.startsWith(`${wl.id}:`)) setSelectedKey(null);
        showToast(`Deleted "${wl.name}"`);
      } else {
        const body = await res.json().catch(() => ({}));
        showToast(body.detail || 'Delete failed');
      }
    } catch {
      showToast('Delete failed — check connection');
    }
  }

  // -------------------------------------------------------------------------
  // Helper stats per watchlist pill
  // -------------------------------------------------------------------------

  const isAnyRefreshing = Object.values(loadingMap).some(Boolean);
  const activeWatchlistObj = watchlists.find((w) => w.id === activeWlId) || null;
  const scopeLabel = activeWatchlistObj ? activeWatchlistObj.name : 'All Watchlists';

  const nextSort = () => {
    const idx = SORT_OPTIONS.findIndex((o) => o.key === sortBy);
    setSortBy(SORT_OPTIONS[(idx + 1) % SORT_OPTIONS.length].key);
  };
  const currentSortLabel = SORT_OPTIONS.find((o) => o.key === sortBy)?.label || 'Top Movers';

  // -------------------------------------------------------------------------
  // Loading skeleton
  // -------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="p-5 space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="surface-card rounded-xl h-[70px] animate-pulse p-3.5">
              <div className="h-2.5 w-20 bg-muted rounded mb-2.5" />
              <div className="h-5 w-28 bg-muted rounded" />
            </div>
          ))}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 surface-card rounded-xl h-[520px] animate-pulse p-4 space-y-3">
            {[1, 2, 3, 4, 5, 6].map((i) => (
              <div key={i} className="h-11 bg-muted/70 rounded-lg" />
            ))}
          </div>
          <div className="lg:col-span-7 surface-card rounded-xl h-[520px] animate-pulse p-5">
            <div className="h-7 w-40 bg-muted rounded mb-4" />
            <div className="h-72 bg-muted/50 rounded-xl" />
          </div>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // Main Render
  // -------------------------------------------------------------------------

  return (
    <div className="min-h-full text-foreground">
      <div className="px-5 pt-4 pb-10 space-y-3.5 max-w-[1680px] mx-auto">
        {/* Top Row: Title + Controls */}
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-baseline gap-3">
            <h1 className="text-[22px] font-bold tracking-[-0.025em] text-foreground">
              Watchlists
            </h1>
            <span className="text-xs font-mono tabular-nums text-muted-foreground">
              {watchlists.length} list{watchlists.length !== 1 ? 's' : ''} ·{' '}
              {Object.values(stocksMap).reduce((n, s) => n + s.length, 0)} positions tracked
            </span>
          </div>

          {/* Command Toolbar */}
          <div className="flex items-center gap-2 flex-wrap">
            {/* Search input */}
            {mode === 'deck' && (
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  ref={searchInputRef}
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter tickers…"
                  className="h-8 w-44 sm:w-52 pl-8 pr-7 rounded-lg bg-card border border-border/85 text-xs text-foreground placeholder:text-muted-foreground/75 focus:outline-none focus:ring-2 focus:ring-ring/50 focus:border-primary/60 transition-all"
                />
                {searchQuery ? (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                ) : (
                  <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 font-mono text-[10px] px-1 rounded bg-muted text-muted-foreground border border-border/60">
                    /
                  </kbd>
                )}
              </div>
            )}

            {/* Mode Switcher: Deck vs Boards */}
            <div className="inline-flex items-center p-0.5 rounded-lg bg-secondary/80 border border-border/80">
              <button
                type="button"
                onClick={() => setMode('deck')}
                className={`h-7 px-2.5 rounded-md text-[11.5px] font-medium inline-flex items-center gap-1.5 transition-all ${
                  mode === 'deck'
                    ? `${selectedClasses} font-semibold`
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Columns2 className="h-3.5 w-3.5" />
                Deck
              </button>
              <button
                type="button"
                onClick={() => setMode('boards')}
                className={`h-7 px-2.5 rounded-md text-[11.5px] font-medium inline-flex items-center gap-1.5 transition-all ${
                  mode === 'boards'
                    ? `${selectedClasses} font-semibold`
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
                Boards
              </button>
            </div>

            {/* Sort cycle */}
            {mode === 'deck' && (
              <button
                type="button"
                onClick={nextSort}
                className="h-8 px-2.5 rounded-lg border border-border/85 bg-card hover:bg-accent text-[11.5px] font-medium text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 transition-colors"
                title="Cycle ticker sort order"
              >
                <ArrowUpDown className="h-3 w-3 text-primary" />
                {currentSortLabel}
              </button>
            )}

            {/* Refresh */}
            <button
              type="button"
              onClick={() => {
                watchlists.forEach((wl) => fetchStocksForWatchlist(wl.id));
                showToast('Refreshing live quotes…');
              }}
              className="h-8 px-2.5 rounded-lg border border-border/85 bg-card hover:bg-accent text-[11.5px] font-medium text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className={`h-3 w-3 ${isAnyRefreshing ? 'animate-spin text-primary' : ''}`} />
              Refresh
            </button>

            {/* Primary CTA */}
            <button
              type="button"
              onClick={() => setShowCreateModal(true)}
              className="h-8 px-3 rounded-lg text-[12px] font-semibold inline-flex items-center gap-1.5 bg-primary text-primary-foreground hover:bg-primary/90 active:scale-[0.98] transition-all shadow-sm"
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={2.5} />
              New Watchlist
            </button>
          </div>
        </div>

        {/* Live Telemetry Pulse Strip */}
        <MarketPulseStrip
          stocks={scopedStocks}
          scopeLabel={scopeLabel}
          onSelectStock={(stock) => {
            setMode('deck');
            setSelectedKey(`${stock._wlId}:${stock.symbol}`);
          }}
        />

        {/* Watchlist Pill Switcher (Deck mode) */}
        {mode === 'deck' && watchlists.length > 0 && (
          <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-0.5">
            {/* "All" pill */}
            <button
              type="button"
              onClick={() => setActiveWlId('all')}
              className={`shrink-0 h-8 px-3 rounded-lg text-xs font-medium inline-flex items-center gap-2 border transition-all ${
                activeWlId === 'all'
                  ? 'bg-primary/15 text-primary border-primary/35 font-semibold'
                  : 'bg-card/80 text-muted-foreground border-border/75 hover:text-foreground hover:bg-accent/70'
              }`}
            >
              <span>All Tickers</span>
              <span className="font-mono text-[10.5px] tabular-nums opacity-75">
                {new Set(Object.values(stocksMap).flat().map((s) => s.symbol)).size}
              </span>
            </button>

            {/* Individual Watchlist pills */}
            {watchlists.map((wl) => {
              const items = stocksMap[wl.id] || [];
              const avg = items.length
                ? items.reduce((sum, s) => sum + (s.quote?.change_percent ?? 0), 0) / items.length
                : null;
              const isActive = activeWlId === wl.id;
              return (
                <div
                  key={wl.id}
                  className={`shrink-0 h-8 rounded-lg border inline-flex items-center transition-all ${
                    isActive
                      ? 'bg-primary/15 text-primary border-primary/35'
                      : 'bg-card/80 text-muted-foreground border-border/75 hover:text-foreground hover:bg-accent/70'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setActiveWlId(wl.id)}
                    className={`h-full px-3 text-xs inline-flex items-center gap-2 ${
                      isActive ? 'font-semibold' : 'font-medium'
                    }`}
                  >
                    <span className="whitespace-nowrap">{wl.name}</span>
                    <span className="font-mono text-[10.5px] tabular-nums opacity-70">
                      {items.length}
                    </span>
                    {avg != null && (
                      <span
                        className={`font-mono text-[10.5px] font-semibold tabular-nums ${
                          avg >= 0 ? 'text-success' : 'text-destructive'
                        }`}
                      >
                        {fmtPct(avg)}
                      </span>
                    )}
                  </button>
                  {isActive && (
                    <div className="flex items-center gap-0.5 pr-1.5 pl-0.5 border-l border-primary/25">
                      <button
                        type="button"
                        onClick={() => {
                          setShowRenameModal(wl);
                          setRenameName(wl.name);
                        }}
                        title="Rename watchlist"
                        className="h-5 w-5 rounded flex items-center justify-center text-primary/75 hover:text-primary hover:bg-primary/15 transition-colors"
                      >
                        <Pencil className="h-2.5 w-2.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setPendingDeleteWl(wl)}
                        title="Delete watchlist"
                        className="h-5 w-5 rounded flex items-center justify-center text-primary/75 hover:text-destructive hover:bg-destructive/15 transition-colors"
                      >
                        <Trash2 className="h-2.5 w-2.5" />
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Main Workspace: Empty state OR Boards View OR Split-Pane Command Deck */}
        {watchlists.length === 0 ? (
          <div className="surface-card rounded-2xl p-12 flex flex-col items-center justify-center text-center max-w-lg mx-auto mt-8">
            <div className="h-12 w-12 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center mb-4">
              <Sparkles className="h-5 w-5 text-primary" />
            </div>
            <h2 className="text-lg font-bold tracking-tight">Build your first Watchlist</h2>
            <p className="text-xs text-muted-foreground mt-1.5 max-w-sm leading-relaxed">
              Group tickers by theme, sector, or conviction to monitor live price action, MA200 positioning, sparklines, and instant AI briefings.
            </p>
            <button
              type="button"
              onClick={() => setShowCreateModal(true)}
              className="mt-5 h-9 px-4 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 bg-primary text-primary-foreground hover:bg-primary/90 shadow-sm"
            >
              <Plus className="h-4 w-4" />
              Create Watchlist
            </button>
          </div>
        ) : mode === 'boards' ? (
          <WatchlistBoardsView
            watchlists={watchlists}
            stocksMap={stocksMap}
            loadingMap={loadingMap}
            onInspectStock={(wlId, stock) => {
              setActiveWlId(wlId);
              setSelectedKey(`${wlId}:${stock.symbol}`);
              setMode('deck');
            }}
            onOpenWatchlist={(wlId) => {
              setActiveWlId(wlId);
              setMode('deck');
            }}
            onAddStock={(wlId) => setAddStockWlId(wlId)}
            onRenameWatchlist={(wl) => {
              setShowRenameModal(wl);
              setRenameName(wl.name);
            }}
            onDeleteWatchlist={(wl) => setPendingDeleteWl(wl)}
            onCreateWatchlist={() => setShowCreateModal(true)}
          />
        ) : (
          /* Split-Pane Command Deck */
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* LEFT PANE: Interactive Ticker Tape */}
            <TickerTapePane
              watchlists={watchlists}
              activeWlId={activeWlId}
              activeWatchlistObj={activeWatchlistObj}
              visibleStocks={visibleStocks}
              selectedStock={selectedStock}
              onSelectKey={setSelectedKey}
              searchQuery={searchQuery}
              quickSymbol={quickSymbol}
              onQuickSymbolChange={(val) => {
                setQuickSymbol(val);
                if (quickError) setQuickError('');
              }}
              quickAdding={quickAdding}
              quickError={quickError}
              onQuickAdd={handleQuickAdd}
            />

            {/* RIGHT PANE: Sticky Live Stock Inspector */}
            <div className="lg:col-span-7 lg:sticky lg:top-4">
              <StockInspector
                stock={selectedStock}
                watchlistName={selectedStock?._wlName}
                activeTab={activeTab}
                onTabChange={(tab) => setActiveTab(tab)}
                ohlcv={selectedStock ? ohlcvMap[selectedStock.symbol] : null}
                ohlcvLoading={selectedStock ? Boolean(ohlcvLoading[selectedStock.symbol]) : false}
                tabData={
                  selectedStock && TAB_ENDPOINTS[activeTab]
                    ? tabDataMap[`${selectedStock.symbol}:${activeTab}`]
                    : undefined
                }
                tabLoading={
                  selectedStock && TAB_ENDPOINTS[activeTab]
                    ? Boolean(tabLoadingMap[`${selectedStock.symbol}:${activeTab}`])
                    : false
                }
                onRemoveStock={handleRemoveStock}
              />
            </div>
          </div>
        )}
      </div>

      <WatchlistModals
        watchlists={watchlists}
        showCreateModal={showCreateModal}
        onCloseCreate={() => {
          setShowCreateModal(false);
          setCreateName('');
          setCreateError('');
        }}
        createName={createName}
        onCreateNameChange={setCreateName}
        createError={createError}
        onCreateSubmit={handleCreate}
        showRenameModal={showRenameModal}
        onCloseRename={() => {
          setShowRenameModal(null);
          setRenameName('');
          setRenameError('');
        }}
        renameName={renameName}
        onRenameNameChange={setRenameName}
        renameError={renameError}
        onRenameSubmit={handleRename}
        addStockWlId={addStockWlId}
        onCloseAddStock={() => {
          setAddStockWlId(null);
          setAddSymbol('');
          setAddError('');
        }}
        addSymbol={addSymbol}
        onAddSymbolChange={setAddSymbol}
        addError={addError}
        addingStock={addingStock}
        onAddStockSubmit={handleModalAddStock}
        pendingDeleteWl={pendingDeleteWl}
        onCloseDelete={() => setPendingDeleteWl(null)}
        onConfirmDelete={handleDeleteWatchlist}
      />

      {/* Floating Toast */}
      {toastMsg && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-popover text-foreground border border-primary/30 text-xs font-medium px-4 py-2 rounded-xl shadow-2xl z-50 pointer-events-none whitespace-nowrap animate-in fade-in slide-in-from-bottom-2 duration-150">
          {toastMsg}
        </div>
      )}
    </div>
  );
}

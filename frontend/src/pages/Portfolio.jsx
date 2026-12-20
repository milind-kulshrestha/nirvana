import { useEffect, useState, useMemo, useRef } from 'react';
import usePortfolioStore from '../stores/portfolioStore';
import useChatStore from '../stores/chatStore';
import useLayoutStore from '../stores/layoutStore';
import PortfolioRow from '../components/PortfolioRow';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from '@/components/ui/dropdown-menu';
import {
  Upload,
  Loader2,
  ChevronDown,
  Wallet,
  TrendingUp,
  TrendingDown,
  Activity,
  Search,
  X,
  PieChart as PieIcon,
  Sparkles,
} from 'lucide-react';
import { fmtCurrency, fmtCompact, fmtPct, fmtDelta } from '../lib/format';
import PageHeader from '../components/PageHeader';
import { selectedClasses } from '../lib/selectedState';

const ACCOUNT_TYPES = [
  'Roth IRA', 'Traditional IRA', 'Rollover IRA', 'SEP IRA', 'SIMPLE IRA',
  '401(k)', '403(b)', 'HSA', '529', 'Joint', 'Custodial', 'Trust', 'Individual',
];

const ALLOC_COLORS = [
  'bg-primary',
  'bg-success',
  'bg-sky-400',
  'bg-violet-400',
  'bg-rose-400',
  'bg-teal-400',
  'bg-muted-foreground/45',
];

function isTradeable(p) {
  const type = (p.position_type || '').toLowerCase();
  const sym = p.symbol || '';
  if (type.includes('cash') || type.includes('money market')) return false;
  if (sym.includes('**') || sym.includes('--') || !sym) return false;
  return true;
}

function SortHeader({ col, sortCol, sortDir, onSort, children, className = '' }) {
  return (
    <button
      type="button"
      onClick={() => onSort(col)}
      className={`flex items-center gap-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground hover:text-foreground transition-colors ${className}`}
    >
      {children}
      {sortCol === col && (
        <span className="text-primary">{sortDir === 'asc' ? '↑' : '↓'}</span>
      )}
    </button>
  );
}

function TelemetryCard({ label, value, subValue, positive, icon: Icon, neutralIcon }) {
  const valueColor =
    positive == null
      ? 'text-foreground'
      : positive
        ? 'text-success'
        : 'text-destructive';

  const badgeTone =
    positive == null || neutralIcon
      ? 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/25'
      : positive
        ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
        : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25';

  return (
    <div className="surface-card rounded-xl px-4 py-3 flex items-center justify-between gap-3">
      <div className="min-w-0">
        <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          {label}
        </div>
        <div className={`text-xl font-bold font-mono tabular-nums tracking-tight mt-1 ${valueColor}`}>
          {value}
        </div>
        {subValue && (
          <div className={`text-[11px] font-mono tabular-nums mt-0.5 ${valueColor} opacity-90`}>
            {subValue}
          </div>
        )}
      </div>
      {Icon && (
        <div className={`h-9 w-9 rounded-xl flex items-center justify-center shrink-0 ${badgeTone}`}>
          <Icon className="h-4 w-4" />
        </div>
      )}
    </div>
  );
}

export default function Portfolio() {
  const {
    positions, accounts, liveQuotes, quotesLoading,
    lastImport, activeAccount, status,
    fetchPositions, importCSV, setActiveAccount, updateAccountType,
  } = usePortfolioStore();

  const activeAccountObj = useMemo(
    () => accounts.find((a) => a.number === activeAccount) || null,
    [accounts, activeAccount],
  );
  const typeEditAccount =
    activeAccountObj || (accounts.length === 1 ? accounts[0] : null);

  const handleSetType = async (type) => {
    if (!typeEditAccount) return;
    try {
      await updateAccountType(typeEditAccount.number, type);
    } catch {
      /* error already logged in store */
    }
  };

  const fileInputRef = useRef(null);
  const [expandedKey, setExpandedKey] = useState(null);
  const [sortCol, setSortCol] = useState('value');
  const [sortDir, setSortDir] = useState('desc');
  const [searchQuery, setSearchQuery] = useState('');
  const [importError, setImportError] = useState(null);

  useEffect(() => {
    fetchPositions();
  }, [fetchPositions]);

  const filtered = useMemo(() => {
    if (activeAccount === 'all') return positions;
    return positions.filter((p) => p.account_number === activeAccount);
  }, [positions, activeAccount]);

  const enriched = useMemo(() => {
    return filtered.map((p) => {
      const live = liveQuotes[p.symbol];
      const tradeable = isTradeable(p);
      const qty = p.quantity || 0;

      if (tradeable && live) {
        const liveValue = qty * live.price;
        const liveTodayDollar = qty * live.change;
        const liveTodayPct = live.changePercent * 100;
        const liveTotalDollar = p.cost_basis_total ? liveValue - p.cost_basis_total : null;
        const liveTotalPct = p.cost_basis_total ? (liveTotalDollar / p.cost_basis_total) * 100 : null;
        return {
          ...p,
          _liveValue: liveValue,
          _liveTodayDollar: liveTodayDollar,
          _liveTodayPct: liveTodayPct,
          _liveTotalDollar: liveTotalDollar,
          _liveTotalPct: liveTotalPct,
        };
      }
      return {
        ...p,
        _liveValue: p.current_value,
        _liveTodayDollar: p.today_gain_loss_dollar,
        _liveTodayPct: p.today_gain_loss_pct,
        _liveTotalDollar: p.total_gain_loss_dollar,
        _liveTotalPct: p.total_gain_loss_pct,
      };
    });
  }, [filtered, liveQuotes]);

  const sorted = useMemo(() => {
    let list = enriched;
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (p) =>
          (p.symbol || '').toLowerCase().includes(q) ||
          (p.description || '').toLowerCase().includes(q)
      );
    }
    if (!sortCol) return list;
    const getter = {
      symbol: (p) => p.symbol || '',
      description: (p) => p.description || '',
      type: (p) => p.position_type || '',
      qty: (p) => p.quantity || 0,
      price: (p) => (liveQuotes[p.symbol]?.price ?? p.broker_price) || 0,
      dayDollar: (p) => p._liveTodayDollar || 0,
      dayPct: (p) => p._liveTodayPct || 0,
      totalDollar: (p) => p._liveTotalDollar || 0,
      totalPct: (p) => p._liveTotalPct || 0,
      value: (p) => p._liveValue || 0,
      pctAcct: (p) => p.percent_of_account || 0,
      avgCost: (p) => p.avg_cost_basis || 0,
    }[sortCol];
    if (!getter) return list;
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...list].sort((a, b) => {
      const va = getter(a);
      const vb = getter(b);
      if (typeof va === 'string') return va.localeCompare(vb) * dir;
      return (va - vb) * dir;
    });
  }, [enriched, searchQuery, sortCol, sortDir, liveQuotes]);

  const summary = useMemo(() => {
    let totalValue = 0;
    let totalCostBasis = 0;
    let totalDayDollar = 0;
    let gainers = 0;
    let losers = 0;
    for (const p of enriched) {
      totalValue += p._liveValue || 0;
      totalCostBasis += p.cost_basis_total || 0;
      totalDayDollar += p._liveTodayDollar || 0;
      if (isTradeable(p)) {
        if ((p._liveTodayPct ?? 0) > 0) gainers++;
        else if ((p._liveTodayPct ?? 0) < 0) losers++;
      }
    }
    const totalPnl = totalValue - totalCostBasis;
    const totalPnlPct = totalCostBasis ? (totalPnl / totalCostBasis) * 100 : 0;
    const dayBase = totalValue - totalDayDollar;
    const dayPct = dayBase ? (totalDayDollar / dayBase) * 100 : 0;
    return { totalValue, totalPnl, totalPnlPct, totalDayDollar, dayPct, gainers, losers };
  }, [enriched]);

  // Top allocation slices (aggregate by symbol)
  const allocations = useMemo(() => {
    if (!summary.totalValue) return [];
    const bySym = new Map();
    enriched.forEach((p) => {
      const val = Math.max(0, p._liveValue || 0);
      if (!val) return;
      bySym.set(p.symbol, (bySym.get(p.symbol) || 0) + val);
    });
    const ranked = [...bySym.entries()].sort((a, b) => b[1] - a[1]);
    const top = ranked.slice(0, 6).map(([sym, val]) => ({
      symbol: sym,
      pct: (val / summary.totalValue) * 100,
    }));
    const otherVal = ranked.slice(6).reduce((sum, [, v]) => sum + v, 0);
    if (otherVal > 0) {
      top.push({ symbol: 'Other', pct: (otherVal / summary.totalValue) * 100 });
    }
    return top;
  }, [enriched, summary.totalValue]);

  const handleSort = (col) => {
    if (sortCol === col) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortCol(col);
      setSortDir('desc');
    }
  };

  const handleImport = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportError(null);
    try {
      await importCSV(file);
    } catch (err) {
      setImportError(err.message);
    }
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const openAgentDrawer = useLayoutStore((s) => s.openAgentDrawer);
  const sendMessage = useChatStore((s) => s.sendMessage);

  const handleReviewWithAI = () => {
    openAgentDrawer();
    sendMessage(
      'Review my portfolio right now: check position concentration, top movers today, upcoming earnings catalysts, and suggest any missing risk alerts.',
    );
  };

  const isEmpty = positions.length === 0 && status !== 'loading';
  const totalMovers = summary.gainers + summary.losers;
  const greenBreadth = totalMovers ? (summary.gainers / totalMovers) * 100 : 50;

  return (
    <div className="flex-1 overflow-y-auto w-full max-w-[1600px] mx-auto px-5 py-5 space-y-4">
      <PageHeader
        title="Portfolio"
        subtitle={
          !isEmpty
            ? `${enriched.length} holding${enriched.length !== 1 ? 's' : ''}${accounts.length ? ` across ${accounts.length} account${accounts.length !== 1 ? 's' : ''}` : ''}`
            : 'Track live holdings, P&L, and allocation across brokerage accounts'
        }
        actions={
          <>
            {quotesLoading && (
              <span className="text-xs font-mono text-primary flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-primary/10 border border-primary/20">
                <Loader2 className="h-3 w-3 animate-spin" /> Syncing live quotes…
              </span>
            )}
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv"
              onChange={handleImport}
              className="hidden"
            />
            {!isEmpty && (
              <Button
                size="sm"
                onClick={handleReviewWithAI}
                className="h-8"
              >
                <Sparkles className="h-3.5 w-3.5 mr-1.5" />
                Review with AI
              </Button>
            )}
            <Button
              variant="outline"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
              disabled={status === 'importing'}
              className="h-8 bg-card border-border/85 hover:bg-accent"
            >
              {status === 'importing' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
              ) : (
                <Upload className="h-3.5 w-3.5 mr-1.5 text-primary" />
              )}
              Import CSV
            </Button>
          </>
        }
      />

      {importError && (
        <div className="text-xs text-destructive bg-destructive/10 border border-destructive/25 rounded-xl px-4 py-2.5">
          {importError}
        </div>
      )}

      {/* Empty state */}
      {isEmpty && (
        <div className="surface-card rounded-2xl flex flex-col items-center justify-center py-16 px-6 text-center max-w-lg mx-auto mt-8">
          <div className="h-12 w-12 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center mb-4">
            <Wallet className="h-5 w-5 text-primary" />
          </div>
          <h2 className="text-base font-semibold text-foreground">No portfolio imported yet</h2>
          <p className="text-xs text-muted-foreground mt-1.5 max-w-sm leading-relaxed">
            Upload a brokerage positions CSV to stream live market valuations, session P&amp;L, and allocation breakdowns.
          </p>
          <Button
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            className="mt-5"
          >
            <Upload className="h-3.5 w-3.5 mr-1.5" />
            Import Brokerage CSV
          </Button>
        </div>
      )}

      {!isEmpty && (
        <>
          {/* KPI Telemetry Strip */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <TelemetryCard
              label="Total Value"
              value={fmtCurrency(summary.totalValue)}
              subValue={`${enriched.length} position${enriched.length !== 1 ? 's' : ''}`}
              icon={Wallet}
              neutralIcon
            />
            <TelemetryCard
              label="Day P&L"
              value={fmtDelta(summary.totalDayDollar, fmtCompact)}
              subValue={fmtPct(summary.dayPct, { signed: true })}
              positive={summary.totalDayDollar >= 0}
              icon={summary.totalDayDollar >= 0 ? TrendingUp : TrendingDown}
            />
            <TelemetryCard
              label="Total P&L"
              value={fmtDelta(summary.totalPnl, fmtCompact)}
              subValue={fmtPct(summary.totalPnlPct, { signed: true })}
              positive={summary.totalPnl >= 0}
              icon={summary.totalPnl >= 0 ? TrendingUp : TrendingDown}
            />
            <div className="surface-card rounded-xl px-4 py-3 flex flex-col justify-between">
              <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                <span className="inline-flex items-center gap-1.5">
                  <Activity className="h-3 w-3 text-primary" />
                  Session Breadth
                </span>
                <span className="font-mono tabular-nums text-[11px] normal-case tracking-normal">
                  <span className="text-success font-semibold">{summary.gainers}↑</span>
                  <span className="mx-1 opacity-40">/</span>
                  <span className="text-destructive font-semibold">{summary.losers}↓</span>
                </span>
              </div>
              <div className="mt-2.5">
                <div className="h-2 w-full rounded-full bg-muted overflow-hidden flex">
                  <div className="h-full bg-success transition-all duration-300" style={{ width: `${greenBreadth}%` }} />
                  <div className="h-full bg-destructive/85 transition-all duration-300" style={{ width: `${100 - greenBreadth}%` }} />
                </div>
                <div className="flex justify-between mt-1.5 text-[10.5px] font-mono tabular-nums text-muted-foreground">
                  <span>{totalMovers ? `${Math.round(greenBreadth)}% advancing` : 'Flat'}</span>
                  <span>{totalMovers ? `${100 - Math.round(greenBreadth)}% declining` : ''}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Visual Allocation Ribbon */}
          {allocations.length > 0 && (
            <div className="surface-card rounded-xl px-4 py-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                  <PieIcon className="h-3 w-3 text-primary" />
                  Top Allocation
                </span>
                <div className="flex items-center gap-3 flex-wrap justify-end">
                  {allocations.map((a, idx) => (
                    <span key={a.symbol} className="inline-flex items-center gap-1.5 text-[11px] font-mono tabular-nums">
                      <span className={`h-2 w-2 rounded-full ${ALLOC_COLORS[idx % ALLOC_COLORS.length]}`} />
                      <span className="text-foreground font-semibold">{a.symbol}</span>
                      <span className="text-muted-foreground">{a.pct.toFixed(1)}%</span>
                    </span>
                  ))}
                </div>
              </div>
              <div className="h-2 w-full rounded-full bg-muted overflow-hidden flex gap-[1.5px]">
                {allocations.map((a, idx) => (
                  <div
                    key={a.symbol}
                    title={`${a.symbol}: ${a.pct.toFixed(1)}%`}
                    className={`h-full first:rounded-l-full last:rounded-r-full transition-all duration-300 ${ALLOC_COLORS[idx % ALLOC_COLORS.length]}`}
                    style={{ width: `${a.pct}%` }}
                  />
                ))}
              </div>
            </div>
          )}

          {/* Account Tabs + Filter + Account Type Control Row */}
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
              {accounts.length > 1 && (
                <>
                  <button
                    type="button"
                    onClick={() => setActiveAccount('all')}
                    className={`h-8 px-3 rounded-lg text-xs font-medium transition-all shrink-0 border ${
                      activeAccount === 'all'
                        ? `${selectedClasses} border-primary/35 font-semibold`
                        : 'bg-card/80 border-border/75 text-muted-foreground hover:text-foreground hover:bg-accent/70'
                    }`}
                  >
                    All Accounts
                  </button>
                  {accounts.map((acct) => (
                    <button
                      type="button"
                      key={acct.number}
                      onClick={() => setActiveAccount(acct.number)}
                      className={`h-8 px-3 rounded-lg text-xs font-medium transition-all shrink-0 border ${
                        activeAccount === acct.number
                          ? `${selectedClasses} border-primary/35 font-semibold`
                          : 'bg-card/80 border-border/75 text-muted-foreground hover:text-foreground hover:bg-accent/70'
                      }`}
                    >
                      {acct.name}
                      {acct.type && (
                        <span className="ml-1.5 opacity-75 font-normal">· {acct.type}</span>
                      )}
                      <span className="ml-1 font-mono opacity-55">{acct.number.slice(-4)}</span>
                    </button>
                  ))}
                </>
              )}
            </div>

            <div className="flex items-center gap-2.5 flex-wrap">
              {typeEditAccount && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-muted-foreground">
                    Account type{accounts.length > 1 ? ` (${typeEditAccount.name})` : ''}:
                  </span>
                  <DropdownMenu>
                    <DropdownMenuTrigger className="inline-flex items-center gap-1.5 h-8 rounded-lg border border-border/85 bg-card px-2.5 text-xs font-medium text-foreground hover:bg-accent transition-colors">
                      {typeEditAccount.type || 'Set type'}
                      <ChevronDown className="h-3 w-3 opacity-60" />
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end" className="max-h-72 overflow-y-auto">
                      {ACCOUNT_TYPES.map((t) => (
                        <DropdownMenuItem key={t} onSelect={() => handleSetType(t)}>
                          {t}
                        </DropdownMenuItem>
                      ))}
                      {typeEditAccount.type && (
                        <>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem
                            onSelect={() => handleSetType(null)}
                            className="text-muted-foreground"
                          >
                            Clear
                          </DropdownMenuItem>
                        </>
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              )}

              <div className="relative">
                <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter holdings…"
                  className="h-8 w-44 pl-8 pr-7 rounded-lg bg-card border border-border/85 text-xs text-foreground placeholder:text-muted-foreground/75 focus:outline-none focus:ring-2 focus:ring-ring/50 focus:border-primary/60"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Obsidian Holdings Table */}
          <div className="surface-card rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <div className="min-w-[940px]">
                {/* Header */}
                <div className="grid grid-cols-[minmax(90px,1fr)_2fr_84px_72px_84px_76px_76px_84px_76px_88px_72px_78px] items-center px-4 py-2.5 gap-1.5 border-b border-border/80 bg-surface/50">
                  <SortHeader col="symbol" sortCol={sortCol} sortDir={sortDir} onSort={handleSort}>Symbol</SortHeader>
                  <SortHeader col="description" sortCol={sortCol} sortDir={sortDir} onSort={handleSort}>Description</SortHeader>
                  <SortHeader col="type" sortCol={sortCol} sortDir={sortDir} onSort={handleSort}>Type</SortHeader>
                  <SortHeader col="qty" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Qty</SortHeader>
                  <SortHeader col="price" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Price</SortHeader>
                  <SortHeader col="dayDollar" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Day $</SortHeader>
                  <SortHeader col="dayPct" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Day %</SortHeader>
                  <SortHeader col="totalDollar" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Total $</SortHeader>
                  <SortHeader col="totalPct" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Total %</SortHeader>
                  <SortHeader col="value" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Value</SortHeader>
                  <SortHeader col="pctAcct" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">% Acct</SortHeader>
                  <SortHeader col="avgCost" sortCol={sortCol} sortDir={sortDir} onSort={handleSort} className="justify-end">Avg Cost</SortHeader>
                </div>

                {/* Rows */}
                <div className="divide-y divide-border/45">
                  {sorted.map((p) => {
                    const key = `${p.account_number}:${p.symbol}`;
                    const tradeable = isTradeable(p);
                    return (
                      <PortfolioRow
                        key={key}
                        position={p}
                        liveQuote={liveQuotes[p.symbol]}
                        isTradeable={tradeable}
                        isExpanded={expandedKey === key}
                        onToggle={() => setExpandedKey(expandedKey === key ? null : key)}
                      />
                    );
                  })}
                </div>
              </div>
            </div>
          </div>

          {lastImport && (
            <div className="text-[11px] font-mono text-muted-foreground/75 text-right">
              Last CSV import: {new Date(lastImport).toLocaleString()}
            </div>
          )}
        </>
      )}
    </div>
  );
}

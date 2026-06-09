import { useEffect, useState, useMemo, useRef } from 'react';
import usePortfolioStore from '../stores/portfolioStore';
import PortfolioRow from '../components/PortfolioRow';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from '@/components/ui/dropdown-menu';
import { Upload, Loader2, ArrowUpDown, ChevronDown } from 'lucide-react';

// Canonical account-type labels (mirror backend derive_account_type)
const ACCOUNT_TYPES = [
  'Roth IRA', 'Traditional IRA', 'Rollover IRA', 'SEP IRA', 'SIMPLE IRA',
  '401(k)', '403(b)', 'HSA', '529', 'Joint', 'Custodial', 'Trust', 'Individual',
];

function isTradeable(p) {
  const type = (p.position_type || '').toLowerCase();
  const sym = (p.symbol || '');
  if (type.includes('cash') || type.includes('money market')) return false;
  if (sym.includes('**') || sym.includes('--') || !sym) return false;
  return true;
}

function SummaryCard({ label, value, subValue, positive }) {
  const color = positive == null
    ? 'text-foreground'
    : positive ? 'text-success' : 'text-destructive';
  return (
    <div className="bg-card border border-border rounded-lg px-4 py-3">
      <div className="text-xs text-muted-foreground mb-1">{label}</div>
      <div className={`text-lg font-bold font-mono ${color}`}>{value}</div>
      {subValue && (
        <div className={`text-xs font-mono ${color}`}>{subValue}</div>
      )}
    </div>
  );
}

function formatDollar(v) {
  if (v == null) return '$0';
  const abs = Math.abs(v);
  const sign = v >= 0 ? '+' : '-';
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1)}k`;
  return `${sign}$${abs.toFixed(2)}`;
}

function formatPct(v) {
  if (v == null) return '';
  return `(${v >= 0 ? '+' : ''}${v.toFixed(2)}%)`;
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
  // The account whose type is editable: the selected tab, or the sole account.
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
  const [sortCol, setSortCol] = useState(null);
  const [sortDir, setSortDir] = useState('asc');
  const [importError, setImportError] = useState(null);

  useEffect(() => {
    fetchPositions();
  }, [fetchPositions]);

  // Filter by active account
  const filtered = useMemo(() => {
    if (activeAccount === 'all') return positions;
    return positions.filter((p) => p.account_number === activeAccount);
  }, [positions, activeAccount]);

  // Compute live values for each position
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
        return { ...p, _liveValue: liveValue, _liveTodayDollar: liveTodayDollar, _liveTodayPct: liveTodayPct, _liveTotalDollar: liveTotalDollar, _liveTotalPct: liveTotalPct };
      }
      return { ...p, _liveValue: p.current_value, _liveTodayDollar: p.today_gain_loss_dollar, _liveTodayPct: p.today_gain_loss_pct, _liveTotalDollar: p.total_gain_loss_dollar, _liveTotalPct: p.total_gain_loss_pct };
    });
  }, [filtered, liveQuotes]);

  // Sort
  const sorted = useMemo(() => {
    if (!sortCol) return enriched;
    const getter = {
      symbol: (p) => p.symbol,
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
    if (!getter) return enriched;
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...enriched].sort((a, b) => {
      const va = getter(a);
      const vb = getter(b);
      if (typeof va === 'string') return va.localeCompare(vb) * dir;
      return (va - vb) * dir;
    });
  }, [enriched, sortCol, sortDir, liveQuotes]);

  // Summary calculations
  const summary = useMemo(() => {
    let totalValue = 0, totalCostBasis = 0, totalDayDollar = 0;
    for (const p of enriched) {
      totalValue += p._liveValue || 0;
      totalCostBasis += p.cost_basis_total || 0;
      totalDayDollar += p._liveTodayDollar || 0;
    }
    const totalPnl = totalValue - totalCostBasis;
    const totalPnlPct = totalCostBasis ? (totalPnl / totalCostBasis) * 100 : 0;
    const dayPct = totalValue ? (totalDayDollar / (totalValue - totalDayDollar)) * 100 : 0;
    return { totalValue, totalPnl, totalPnlPct, totalDayDollar, dayPct };
  }, [enriched]);

  const handleSort = (col) => {
    if (sortCol === col) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortCol(col);
      setSortDir('asc');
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
    // Reset input so re-uploading the same file works
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const SortHeader = ({ col, children, className = '' }) => (
    <button
      onClick={() => handleSort(col)}
      className={`flex items-center gap-0.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground transition-colors ${className}`}
    >
      {children}
      {sortCol === col && (
        <span className="text-primary">{sortDir === 'asc' ? '↑' : '↓'}</span>
      )}
    </button>
  );

  const isEmpty = positions.length === 0 && status !== 'loading';

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-foreground">Portfolio</h1>
        <div className="flex items-center gap-2">
          {quotesLoading && (
            <span className="text-xs text-muted-foreground flex items-center gap-1">
              <Loader2 className="h-3 w-3 animate-spin" /> Fetching quotes...
            </span>
          )}
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv"
            onChange={handleImport}
            className="hidden"
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={status === 'importing'}
          >
            {status === 'importing' ? (
              <Loader2 className="h-4 w-4 animate-spin mr-1" />
            ) : (
              <Upload className="h-4 w-4 mr-1" />
            )}
            Import CSV
          </Button>
        </div>
      </div>

      {importError && (
        <div className="text-sm text-destructive bg-destructive/10 border border-destructive/20 rounded px-3 py-2">
          {importError}
        </div>
      )}

      {/* Empty state */}
      {isEmpty && (
        <div className="flex flex-col items-center justify-center py-20 text-center">
          <div className="text-muted-foreground text-sm mb-4">
            No portfolio data yet. Import a brokerage CSV to get started.
          </div>
          <Button
            variant="outline"
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload className="h-4 w-4 mr-2" />
            Import CSV
          </Button>
        </div>
      )}

      {/* Summary cards + table */}
      {!isEmpty && (
        <>
          {/* Summary cards */}
          <div className="grid grid-cols-3 gap-3">
            <SummaryCard
              label="Total Value"
              value={`$${summary.totalValue.toLocaleString(undefined, { maximumFractionDigits: 0 })}`}
            />
            <SummaryCard
              label="Day P&L"
              value={formatDollar(summary.totalDayDollar)}
              subValue={formatPct(summary.dayPct)}
              positive={summary.totalDayDollar >= 0}
            />
            <SummaryCard
              label="Total P&L"
              value={formatDollar(summary.totalPnl)}
              subValue={formatPct(summary.totalPnlPct)}
              positive={summary.totalPnl >= 0}
            />
          </div>

          {/* Account tabs */}
          {accounts.length > 1 && (
            <div className="flex gap-1 overflow-x-auto pb-1">
              <button
                onClick={() => setActiveAccount('all')}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors shrink-0
                  ${activeAccount === 'all' ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground hover:text-foreground'}`}
              >
                All
              </button>
              {accounts.map((acct) => (
                <button
                  key={acct.number}
                  onClick={() => setActiveAccount(acct.number)}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors shrink-0
                    ${activeAccount === acct.number ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground hover:text-foreground'}`}
                >
                  {acct.name}
                  {acct.type && (
                    <span className="ml-1.5 opacity-70 font-normal">· {acct.type}</span>
                  )}
                  <span className="ml-1 opacity-50">{acct.number.slice(-4)}</span>
                </button>
              ))}
            </div>
          )}

          {/* Account type override */}
          {typeEditAccount && (
            <div className="flex items-center gap-2 text-xs">
              <span className="text-muted-foreground">
                Account type{accounts.length > 1 ? ` for ${typeEditAccount.name}` : ''}:
              </span>
              <DropdownMenu>
                <DropdownMenuTrigger className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-1 font-medium text-foreground hover:bg-muted transition-colors">
                  {typeEditAccount.type || 'Set type'}
                  <ChevronDown className="h-3 w-3 opacity-60" />
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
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

          {/* Table header */}
          <div className="grid grid-cols-[minmax(80px,1fr)_2fr_80px_70px_80px_70px_70px_80px_70px_80px_70px_70px] items-center px-3 py-2 gap-1 border-b border-border">
            <SortHeader col="symbol">Symbol</SortHeader>
            <SortHeader col="description">Description</SortHeader>
            <SortHeader col="type">Type</SortHeader>
            <SortHeader col="qty" className="justify-end">Qty</SortHeader>
            <SortHeader col="price" className="justify-end">Price</SortHeader>
            <SortHeader col="dayDollar" className="justify-end">Day $</SortHeader>
            <SortHeader col="dayPct" className="justify-end">Day %</SortHeader>
            <SortHeader col="totalDollar" className="justify-end">Total $</SortHeader>
            <SortHeader col="totalPct" className="justify-end">Total %</SortHeader>
            <SortHeader col="value" className="justify-end">Value</SortHeader>
            <SortHeader col="pctAcct" className="justify-end">% Acct</SortHeader>
            <SortHeader col="avgCost" className="justify-end">Avg Cost</SortHeader>
          </div>

          {/* Rows */}
          <div className="space-y-0">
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

          {/* Footer info */}
          {lastImport && (
            <div className="text-xs text-muted-foreground text-right pt-2">
              Last import: {new Date(lastImport).toLocaleString()}
            </div>
          )}
        </>
      )}
    </div>
  );
}

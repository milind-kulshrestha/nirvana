import { Plus, CornerDownLeft } from 'lucide-react';
import Sparkline from './Sparkline';

function fmtPrice(n) {
  return n != null ? `$${Number(n).toFixed(2)}` : '—';
}

function fmtPct(n) {
  if (n == null) return '—';
  return `${n >= 0 ? '+' : ''}${Number(n).toFixed(2)}%`;
}

function fmtSigned(n) {
  if (n == null) return '—';
  return `${n >= 0 ? '+' : '-'}$${Math.abs(Number(n)).toFixed(2)}`;
}

export default function TickerTapePane({
  watchlists,
  activeWlId,
  activeWatchlistObj,
  visibleStocks,
  selectedStock,
  onSelectKey,
  searchQuery,
  quickSymbol,
  onQuickSymbolChange,
  quickAdding,
  quickError,
  onQuickAdd,
}) {
  return (
    <div className="lg:col-span-5 surface-card rounded-xl overflow-hidden flex flex-col">
      {/* Inline Quick-Add Ticker Bar */}
      <form
        onSubmit={onQuickAdd}
        className="px-3.5 py-2.5 border-b border-border/75 bg-surface/55 flex items-center gap-2"
      >
        <div className="relative flex-1">
          <Plus className="h-3.5 w-3.5 text-primary absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={quickSymbol}
            onChange={(e) => onQuickSymbolChange(e.target.value.toUpperCase())}
            placeholder={`Quick add ticker to ${activeWatchlistObj ? activeWatchlistObj.name : watchlists[0]?.name || 'watchlist'} (e.g. NVDA)…`}
            maxLength={20}
            className="w-full h-8 pl-8 pr-8 rounded-lg bg-background/80 border border-border/80 text-xs font-mono uppercase placeholder:normal-case placeholder:font-sans placeholder:text-muted-foreground/70 focus:outline-none focus:ring-2 focus:ring-ring/50 focus:border-primary/60 transition-all"
          />
          {quickSymbol && (
            <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground/70">
              <CornerDownLeft className="h-3 w-3" />
            </span>
          )}
        </div>
        <button
          type="submit"
          disabled={quickAdding || !quickSymbol.trim()}
          className="h-8 px-3 rounded-lg text-[11.5px] font-semibold bg-primary/15 text-primary ring-1 ring-inset ring-primary/30 hover:bg-primary/25 disabled:opacity-40 disabled:pointer-events-none transition-colors shrink-0"
        >
          {quickAdding ? 'Adding…' : 'Add'}
        </button>
      </form>
      {quickError && (
        <div className="px-3.5 py-1.5 text-[11px] text-destructive bg-destructive/10 border-b border-destructive/20">
          {quickError}
        </div>
      )}

      {/* Column Header */}
      <div className="px-3.5 py-2 border-b border-border/70 bg-surface/35 grid grid-cols-[minmax(0,1.45fr)_74px_minmax(0,1fr)_72px] gap-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
        <span>Ticker</span>
        <span className="text-center">Trend</span>
        <span className="text-right">Price</span>
        <span className="text-right">Day %</span>
      </div>

      {/* Ticker Rows */}
      {visibleStocks.length === 0 ? (
        <div className="py-14 px-6 text-center">
          <p className="text-xs font-medium text-foreground">
            {searchQuery ? `No tickers match "${searchQuery}"` : 'No tickers in this watchlist yet'}
          </p>
          <p className="text-[11px] text-muted-foreground mt-1">
            {searchQuery
              ? 'Press Esc to clear your search filter.'
              : 'Type a symbol like AAPL, NVDA, or MSFT in the bar above and press Enter.'}
          </p>
        </div>
      ) : (
        <div className="divide-y divide-border/45 max-h-[calc(100vh-300px)] min-h-[360px] overflow-y-auto">
          {visibleStocks.map((s) => {
            const rowKey = `${s._wlId}:${s.symbol}`;
            const isSelected = selectedStock && `${selectedStock._wlId}:${selectedStock.symbol}` === rowKey;
            const change = s.quote?.change ?? 0;
            const cp = s.quote?.change_percent ?? 0;
            const up = cp >= 0;
            const aboveMA = s.ma_200 && s.quote?.price > s.ma_200;

            return (
              <div
                key={rowKey}
                role="button"
                tabIndex={0}
                onClick={() => onSelectKey(rowKey)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectKey(rowKey);
                  }
                }}
                className={`relative px-3.5 py-2.5 grid grid-cols-[minmax(0,1.45fr)_74px_minmax(0,1fr)_72px] items-center gap-2 cursor-pointer select-none transition-colors duration-fast ${
                  isSelected
                    ? 'bg-primary/[0.11]'
                    : 'hover:bg-accent/55'
                }`}
              >
                {/* 2px Left Momentum / Active Edge Bar */}
                <span
                  className={`absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-r-full transition-colors ${
                    isSelected
                      ? 'bg-primary'
                      : up
                        ? 'bg-success/55'
                        : 'bg-destructive/55'
                  }`}
                />

                {/* Ticker + Name + MA200 Dot */}
                <div className="min-w-0 pl-1">
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`font-mono text-[13px] font-bold tracking-tight ${
                        isSelected ? 'text-primary' : 'text-foreground'
                      }`}
                    >
                      {s.symbol}
                    </span>
                    {s.ma_200 && (
                      <span
                        title={
                          aboveMA
                            ? `Above 200-day MA (${fmtPrice(s.ma_200)})`
                            : `Below 200-day MA (${fmtPrice(s.ma_200)})`
                        }
                        className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                          aboveMA ? 'bg-success' : 'bg-warning'
                        }`}
                      />
                    )}
                    {activeWlId === 'all' && s._wlName && (
                      <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-secondary/90 text-muted-foreground truncate max-w-[82px]">
                        {s._wlName}
                      </span>
                    )}
                  </div>
                  {s.name && (
                    <div className="text-[11px] text-muted-foreground truncate mt-0.5">
                      {s.name}
                    </div>
                  )}
                </div>

                {/* Smooth Gradient Sparkline */}
                <div className="flex justify-center">
                  <Sparkline points={s.spark} dir={cp} w={70} h={24} />
                </div>

                {/* Price + Signed Dollar Delta */}
                <div className="text-right">
                  <div className="font-mono text-[12.5px] font-semibold tabular-nums text-foreground">
                    {fmtPrice(s.quote?.price)}
                  </div>
                  <div
                    className={`font-mono text-[10.5px] tabular-nums ${
                      up ? 'text-success/90' : 'text-destructive/90'
                    }`}
                  >
                    {fmtSigned(change)}
                  </div>
                </div>

                {/* Vibrant % Pill */}
                <div className="flex justify-end">
                  <span
                    className={`min-w-[64px] text-center px-2 py-1 rounded-md font-mono text-[11px] font-semibold tabular-nums ${
                      up
                        ? 'bg-success/15 text-success ring-1 ring-inset ring-success/20'
                        : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/20'
                    }`}
                  >
                    {fmtPct(cp)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Subtle Keyboard Legend Footer */}
      <div className="px-3.5 py-2 border-t border-border/70 bg-surface/40 flex items-center justify-between text-[10.5px] text-muted-foreground">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex items-center gap-1">
            <kbd className="font-mono text-[9.5px] px-1 py-0.5 rounded bg-muted border border-border/70">↑↓</kbd>
            <span>Step</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <kbd className="font-mono text-[9.5px] px-1 py-0.5 rounded bg-muted border border-border/70">/</kbd>
            <span>Filter</span>
          </span>
        </div>
        <span className="inline-flex items-center gap-2 font-mono text-[10px]">
          <span className="inline-flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            &gt;MA200
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-warning" />
            &lt;MA200
          </span>
        </span>
      </div>
    </div>
  );
}

import { TrendingUp, TrendingDown, Activity, Flame, ArrowDownRight, ArrowUpRight } from 'lucide-react';

function fmtPct(n) {
  if (n == null || Number.isNaN(n)) return '—';
  return `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`;
}

/**
 * Top telemetry pulse strip for the Watchlists Command Deck.
 * Shows equal-weighted day performance, gainers/losers breadth bar,
 * MA200 trend health, and clickable Leader / Laggard spotlight pills.
 */
export default function MarketPulseStrip({ stocks, scopeLabel, onSelectStock }) {
  const count = stocks.length;
  const gainers = stocks.filter((s) => (s.quote?.change_percent ?? 0) > 0).length;
  const losers = stocks.filter((s) => (s.quote?.change_percent ?? 0) < 0).length;
  const avgDay = count
    ? stocks.reduce((sum, s) => sum + (s.quote?.change_percent ?? 0), 0) / count
    : 0;

  const withMa = stocks.filter((s) => s.ma_200 && s.quote?.price);
  const aboveMa = withMa.filter((s) => s.quote.price > s.ma_200).length;
  const maPct = withMa.length ? Math.round((aboveMa / withMa.length) * 100) : null;

  const sortedByMove = [...stocks].sort(
    (a, b) => (b.quote?.change_percent ?? -Infinity) - (a.quote?.change_percent ?? -Infinity)
  );
  const leader = sortedByMove[0] || null;
  const laggard = sortedByMove.length > 1 ? sortedByMove[sortedByMove.length - 1] : null;

  const breadthUpPct = count ? (gainers / count) * 100 : 50;
  const avgPositive = avgDay >= 0;

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
      {/* Tile 1: Equal-weighted Day Pulse */}
      <div className="surface-card rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
            <Activity className="h-3 w-3 text-primary" />
            <span className="truncate">{scopeLabel} Pulse</span>
          </div>
          <div className="flex items-baseline gap-2 mt-1">
            <span
              className={`font-mono text-lg font-bold tabular-nums tracking-tight ${
                count === 0
                  ? 'text-muted-foreground'
                  : avgPositive
                    ? 'text-success'
                    : 'text-destructive'
              }`}
            >
              {count ? fmtPct(avgDay) : '—'}
            </span>
            <span className="text-[11px] text-muted-foreground font-mono tabular-nums">
              {count} ticker{count !== 1 ? 's' : ''}
            </span>
          </div>
        </div>
        <div
          className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 ${
            count === 0
              ? 'bg-muted text-muted-foreground'
              : avgPositive
                ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
                : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25'
          }`}
        >
          {avgPositive ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />}
        </div>
      </div>

      {/* Tile 2: Market Breadth */}
      <div className="surface-card rounded-xl px-3.5 py-2.5 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          <span>Session Breadth</span>
          <span className="font-mono tabular-nums text-[11px] normal-case tracking-normal">
            <span className="text-success font-semibold">{gainers}↑</span>
            <span className="mx-1 opacity-40">/</span>
            <span className="text-destructive font-semibold">{losers}↓</span>
          </span>
        </div>
        <div className="mt-2">
          <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden flex">
            {count > 0 ? (
              <>
                <div
                  className="h-full bg-success transition-all duration-300"
                  style={{ width: `${breadthUpPct}%` }}
                />
                <div
                  className="h-full bg-destructive/85 transition-all duration-300"
                  style={{ width: `${100 - breadthUpPct}%` }}
                />
              </>
            ) : null}
          </div>
          <div className="flex justify-between mt-1 text-[10.5px] text-muted-foreground font-mono tabular-nums">
            <span>{count ? `${Math.round(breadthUpPct)}% green` : 'No quotes'}</span>
            <span>{count ? `${100 - Math.round(breadthUpPct)}% red` : ''}</span>
          </div>
        </div>
      </div>

      {/* Tile 3: Trend Health (MA200) */}
      <div className="surface-card rounded-xl px-3.5 py-2.5 flex flex-col justify-between">
        <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          <span>Above 200-Day MA</span>
          <span className="font-mono tabular-nums text-[11px] font-semibold text-foreground normal-case tracking-normal">
            {maPct != null ? `${maPct}%` : '—'}
          </span>
        </div>
        <div className="mt-2">
          <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-primary to-success transition-all duration-300"
              style={{ width: `${maPct ?? 0}%` }}
            />
          </div>
          <div className="flex justify-between mt-1 text-[10.5px] text-muted-foreground font-mono tabular-nums">
            <span>{withMa.length ? `${aboveMa} of ${withMa.length} bullish` : 'Awaiting MA200'}</span>
          </div>
        </div>
      </div>

      {/* Tile 4: Top Mover & Laggard Spotlights */}
      <div className="surface-card rounded-xl px-3.5 py-2.5 flex flex-col justify-between gap-1.5">
        <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          <Flame className="h-3 w-3 text-primary" />
          <span>Movers Spotlight</span>
        </div>
        {leader ? (
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              type="button"
              onClick={() => onSelectStock?.(leader)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold tabular-nums bg-success/12 text-success ring-1 ring-inset ring-success/25 hover:bg-success/20 transition-colors"
            >
              <ArrowUpRight className="h-3 w-3" />
              {leader.symbol} {fmtPct(leader.quote?.change_percent)}
            </button>
            {laggard && laggard.symbol !== leader.symbol && (
              <button
                type="button"
                onClick={() => onSelectStock?.(laggard)}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold tabular-nums bg-destructive/12 text-destructive ring-1 ring-inset ring-destructive/25 hover:bg-destructive/20 transition-colors"
              >
                <ArrowDownRight className="h-3 w-3" />
                {laggard.symbol} {fmtPct(laggard.quote?.change_percent)}
              </button>
            )}
          </div>
        ) : (
          <span className="text-[11px] text-muted-foreground">Add tickers to track movers</span>
        )}
      </div>
    </div>
  );
}

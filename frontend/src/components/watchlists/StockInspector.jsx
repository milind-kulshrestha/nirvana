import { useCallback } from 'react';
import {
  CandlestickChart as ChartIcon,
  Building2,
  CalendarRange,
  Users,
  BookOpen,
  Trash2,
  TrendingUp,
  TrendingDown,
  BarChart2,
} from 'lucide-react';
import CandlestickChart from '../CandlestickChart';
import Fundamentals from '../Fundamentals';
import Earnings from '../Earnings';
import InsiderTrades from '../InsiderTrades';
import ResearchPanel from '../ResearchPanel';
import SendToAIButton from '../SendToAIButton';
import { useAISerializable } from '../../hooks/useAISerializable';
import { selectedClasses } from '../../lib/selectedState';

function fmtPrice(n) {
  if (n == null) return '—';
  return '$' + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function fmtPct(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
}
function fmtSigned(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2);
}
function fmtVol(v) {
  if (!v) return null;
  if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(0)}K`;
  return String(v);
}

const INSPECTOR_TABS = [
  { id: 'chart', label: 'Chart', icon: ChartIcon },
  { id: 'fundamentals', label: 'Fundamentals', icon: Building2 },
  { id: 'earnings', label: 'Earnings', icon: CalendarRange },
  { id: 'insiders', label: 'Insiders', icon: Users },
  { id: 'research', label: 'Research', icon: BookOpen },
];

/**
 * Heat-scaled return tile color based on return magnitude.
 */
function heatTileClass(val) {
  const abs = Math.abs(val);
  if (val >= 0) {
    if (abs >= 15) return 'bg-success/20 text-success border-success/35';
    if (abs >= 4) return 'bg-success/14 text-success border-success/25';
    return 'bg-success/8 text-success border-success/15';
  }
  if (abs >= 15) return 'bg-destructive/20 text-destructive border-destructive/35';
  if (abs >= 4) return 'bg-destructive/14 text-destructive border-destructive/25';
  return 'bg-destructive/8 text-destructive border-destructive/15';
}

function MA200Gauge({ price, ma200 }) {
  if (!ma200 || !price) return null;
  const distPct = ((price - ma200) / ma200) * 100;
  const above = distPct >= 0;
  // Clamp gauge display between -35% and +35%
  const clamped = Math.max(-35, Math.min(35, distPct));
  const markerPos = ((clamped + 35) / 70) * 100;

  return (
    <div className="rounded-xl bg-surface/80 border border-border/75 px-3.5 py-2.5">
      <div className="flex items-center justify-between text-[11px] mb-1.5">
        <span className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
          200-Day Moving Average
        </span>
        <div className="flex items-center gap-2 font-mono tabular-nums">
          <span className="text-muted-foreground">{fmtPrice(ma200)}</span>
          <span
            className={`font-semibold px-1.5 py-0.5 rounded text-[10.5px] ${
              above ? 'bg-success/15 text-success' : 'bg-warning/15 text-warning'
            }`}
          >
            {above ? '▲' : '▼'} {fmtPct(distPct)}
          </span>
        </div>
      </div>

      {/* Horizontal visual bar with center pivot */}
      <div className="relative h-2 rounded-full bg-muted overflow-visible">
        {/* Center line (MA200) */}
        <div className="absolute left-1/2 top-[-2px] bottom-[-2px] w-[1.5px] bg-muted-foreground/50 z-10" />
        {/* Fill from center to marker */}
        <div
          className={`absolute top-0 bottom-0 rounded-full transition-all duration-300 ${
            above ? 'bg-success/65' : 'bg-warning/65'
          }`}
          style={{
            left: above ? '50%' : `${markerPos}%`,
            width: `${Math.abs(markerPos - 50)}%`,
          }}
        />
        {/* Glowing marker dot */}
        <div
          className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 h-3 w-3 rounded-full border-2 border-card shadow-sm transition-all duration-300 z-20 ${
            above ? 'bg-success' : 'bg-warning'
          }`}
          style={{ left: `${markerPos}%` }}
        />
      </div>
      <div className="flex justify-between mt-1 text-[9.5px] font-mono text-muted-foreground/70 tabular-nums">
        <span>-35%</span>
        <span>MA200</span>
        <span>+35%</span>
      </div>
    </div>
  );
}

/**
 * Sticky Live Stock Inspector — right pane of the Watchlists Command Deck.
 */
export default function StockInspector({
  stock,
  watchlistName,
  activeTab,
  onTabChange,
  ohlcv,
  ohlcvLoading,
  tabData,
  tabLoading,
  onRemoveStock,
}) {
  const quote = stock?.quote || {};
  const price = quote.price ?? null;
  const change = quote.change ?? 0;
  const changePct = quote.change_percent ?? 0;
  const up = change >= 0;
  const ma200 = stock?.ma_200 ?? null;
  const aboveMA = ma200 && price != null && price > ma200;
  const vol = fmtVol(quote.volume);

  const serializeFn = useCallback(() => {
    if (!stock) return null;
    return {
      type: 'stock-quote',
      symbol: stock.symbol,
      name: stock.name || null,
      watchlist: watchlistName || null,
      price,
      change,
      changePercent: changePct,
      volume: quote.volume || null,
      ma200,
      isAboveMA: Boolean(aboveMA),
      performance: stock.performance || null,
    };
  }, [stock, watchlistName, price, change, changePct, quote.volume, ma200, aboveMA]);

  const aiRef = useAISerializable(stock ? `inspector-${stock.symbol}` : 'inspector-empty', serializeFn);

  if (!stock) {
    return (
      <div className="surface-card rounded-xl h-full min-h-[460px] flex flex-col items-center justify-center p-8 text-center">
        <div className="h-12 w-12 rounded-2xl bg-primary/10 ring-1 ring-inset ring-primary/25 flex items-center justify-center mb-4">
          <BarChart2 className="h-5 w-5 text-primary" />
        </div>
        <h3 className="text-base font-semibold text-foreground tracking-tight">
          Select any ticker to inspect
        </h3>
        <p className="text-xs text-muted-foreground mt-1.5 max-w-xs leading-relaxed">
          Click a stock on the left — or use <kbd className="font-mono px-1 py-0.5 rounded bg-muted text-foreground text-[10px]">↑</kbd>{' '}
          <kbd className="font-mono px-1 py-0.5 rounded bg-muted text-foreground text-[10px]">↓</kbd> arrow keys — to stream its chart, MA200 gauge, returns, fundamentals, earnings, and AI analysis.
        </p>
      </div>
    );
  }

  const perf = stock.performance;
  const perfTiles = perf
    ? [
        ['1D', perf.one_day_return],
        ['1W', perf.one_week_return],
        ['1M', perf.one_month_return],
        ['3M', perf.three_month_return],
        ['YTD', perf.ytd_return],
        ['1Y', perf.one_year_return],
      ].filter(([, val]) => val != null)
    : [];

  return (
    <div
      ref={aiRef}
      key={stock.symbol}
      className="surface-card rounded-xl flex flex-col overflow-hidden animate-in fade-in duration-150"
    >
      {/* Hero Header */}
      <div className="px-5 pt-4 pb-3.5 border-b border-border/80 bg-gradient-to-b from-surface/70 to-transparent">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          {/* Left: Symbol + Name + Meta pills */}
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h2 className="font-mono text-2xl font-bold tracking-tight text-foreground leading-none">
                {stock.symbol}
              </h2>
              {watchlistName && (
                <span className="text-[10.5px] font-medium px-2 py-0.5 rounded-md bg-secondary/90 text-muted-foreground border border-border/70">
                  {watchlistName}
                </span>
              )}
              {vol && (
                <span className="text-[11px] font-mono tabular-nums text-muted-foreground">
                  Vol {vol}
                </span>
              )}
            </div>
            {stock.name && (
              <p className="text-[13px] text-muted-foreground mt-1 truncate">
                {stock.name}
              </p>
            )}
          </div>

          {/* Right: Price + Delta + Actions */}
          <div className="flex items-start gap-4">
            <div className="text-right">
              <div className="font-mono text-[26px] font-bold tabular-nums tracking-[-0.03em] leading-none text-foreground">
                {fmtPrice(price)}
              </div>
              <div className="mt-1.5 flex items-center justify-end gap-1.5">
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11.5px] font-mono font-semibold tabular-nums ${
                    up
                      ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
                      : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25'
                  }`}
                >
                  {up ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
                  {fmtSigned(change)} ({fmtPct(changePct)})
                </span>
              </div>
            </div>

            <div className="flex items-center gap-1.5 pt-0.5">
              <SendToAIButton
                componentId={`inspector-${stock.symbol}`}
                label={`Ask Nirvana AI about ${stock.symbol}`}
              />
              {onRemoveStock && (
                <button
                  type="button"
                  onClick={() => onRemoveStock(stock._wlId, stock.id, stock.symbol)}
                  title={`Remove ${stock.symbol} from watchlist`}
                  className="h-7 w-7 rounded-lg border border-border/80 bg-surface/60 text-muted-foreground hover:text-destructive hover:border-destructive/35 hover:bg-destructive/10 flex items-center justify-center transition-colors"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Telemetry row: MA200 Gauge + Multi-period Return Heatmap */}
        {(ma200 || perfTiles.length > 0) && (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-2.5 mt-3.5">
            {ma200 && (
              <div className={perfTiles.length > 0 ? 'xl:col-span-5' : 'xl:col-span-12'}>
                <MA200Gauge price={price} ma200={ma200} />
              </div>
            )}
            {perfTiles.length > 0 && (
              <div
                className={`${
                  ma200 ? 'xl:col-span-7' : 'xl:col-span-12'
                } grid grid-cols-3 sm:grid-cols-6 gap-1.5`}
              >
                {perfTiles.map(([label, val]) => (
                  <div
                    key={label}
                    className={`rounded-xl border px-2.5 py-2 flex flex-col justify-between transition-colors ${heatTileClass(val)}`}
                  >
                    <span className="text-[9.5px] font-sans font-semibold uppercase tracking-[0.08em] opacity-75">
                      {label}
                    </span>
                    <span className="font-mono text-[12px] font-bold tabular-nums mt-1">
                      {fmtPct(val)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Segmented Deep-Dive Navigation */}
      <div className="px-5 pt-3 pb-2 flex items-center justify-between gap-2 border-b border-border/60 bg-surface/35">
        <div className="inline-flex items-center gap-1 p-0.5 rounded-lg bg-secondary/75 border border-border/70 overflow-x-auto no-scrollbar">
          {INSPECTOR_TABS.map(({ id, label, icon: Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onTabChange(id)}
                className={`inline-flex items-center gap-1.5 h-7 px-3 rounded-md text-[11.5px] font-medium transition-all duration-fast whitespace-nowrap ${
                  active
                    ? `${selectedClasses} font-semibold shadow-sm`
                    : 'text-muted-foreground hover:text-foreground hover:bg-accent/50'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Tab Body */}
      <div className="p-4 flex-1 min-h-[360px]">
        {activeTab === 'chart' && (
          <div>
            {ohlcvLoading && !ohlcv ? (
              <div className="h-[340px] rounded-xl bg-surface/60 border border-border/60 flex flex-col items-center justify-center gap-2">
                <div className="h-5 w-5 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
                <span className="text-xs text-muted-foreground font-mono">
                  Loading {stock.symbol} chart…
                </span>
              </div>
            ) : (
              <CandlestickChart symbol={stock.symbol} ohlcv={ohlcv || []} />
            )}
          </div>
        )}

        {activeTab === 'research' && <ResearchPanel symbol={stock.symbol} />}

        {activeTab !== 'chart' && activeTab !== 'research' && (() => {
          if (tabLoading && tabData === undefined) {
            return (
              <div className="h-48 flex flex-col items-center justify-center gap-2 text-xs text-muted-foreground">
                <div className="h-5 w-5 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
                <span>Loading {activeTab}…</span>
              </div>
            );
          }
          if (tabData == null) {
            return (
              <div className="h-44 rounded-xl bg-surface/50 border border-dashed border-border flex items-center justify-center text-xs text-muted-foreground">
                No {activeTab} data available for {stock.symbol}
              </div>
            );
          }
          if (activeTab === 'fundamentals') return <Fundamentals data={tabData} />;
          if (activeTab === 'earnings') return <Earnings data={tabData} symbol={stock.symbol} />;
          if (activeTab === 'insiders') return <InsiderTrades data={tabData} />;
          return null;
        })()}
      </div>
    </div>
  );
}

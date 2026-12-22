import { useCallback } from 'react';
import {
  CandlestickChart as ChartIcon,
  Building2,
  CalendarRange,
  Users,
  BookOpen,
  TrendingUp,
  TrendingDown,
  Wallet,
  Banknote,
} from 'lucide-react';
import CandlestickChart from '../CandlestickChart';
import Fundamentals from '../Fundamentals';
import Earnings from '../Earnings';
import InsiderTrades from '../InsiderTrades';
import ResearchPanel from '../ResearchPanel';
import SendToAIButton from '../SendToAIButton';
import { useAISerializable } from '../../hooks/useAISerializable';
import { selectedClasses } from '../../lib/selectedState';
import { fmtCurrency, fmtCompact, fmtPct, fmtDelta } from '../../lib/format';

const INSPECTOR_TABS = [
  { id: 'chart', label: 'Chart', icon: ChartIcon },
  { id: 'fundamentals', label: 'Fundamentals', icon: Building2 },
  { id: 'earnings', label: 'Earnings', icon: CalendarRange },
  { id: 'insiders', label: 'Insiders', icon: Users },
  { id: 'research', label: 'Research', icon: BookOpen },
];

function MetricTile({ label, primary, secondary, tone = 'neutral' }) {
  const toneClass =
    tone === 'positive'
      ? 'text-success'
      : tone === 'negative'
        ? 'text-destructive'
        : 'text-foreground';

  return (
    <div className="rounded-xl bg-surface/80 border border-border/75 px-3 py-2.5 flex flex-col justify-between">
      <span className="text-[9.5px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
        {label}
      </span>
      <span className={`font-mono text-[14px] font-bold tabular-nums tracking-tight mt-1 ${toneClass}`}>
        {primary}
      </span>
      {secondary && (
        <span className={`font-mono text-[10.5px] tabular-nums mt-0.5 ${tone === 'neutral' ? 'text-muted-foreground' : `${toneClass} opacity-85`}`}>
          {secondary}
        </span>
      )}
    </div>
  );
}

/**
 * Sticky Live Position Inspector — right pane of the Portfolio Command Deck.
 */
export default function PositionInspector({
  position,
  liveQuote,
  isTradeable,
  portfolioTotal,
  accountLabel,
  activeTab,
  onTabChange,
  ohlcv,
  ohlcvLoading,
  tabData,
  tabLoading,
}) {
  const hasLive = Boolean(isTradeable && liveQuote);
  const price = hasLive ? liveQuote.price : position?.broker_price ?? null;
  const dayDollar = position?._liveTodayDollar ?? null;
  const dayPct = position?._liveTodayPct ?? null;
  const totalDollar = position?._liveTotalDollar ?? null;
  const totalPct = position?._liveTotalPct ?? null;
  const value = position?._liveValue ?? null;
  const qty = position?.quantity ?? null;
  const weightPct =
    portfolioTotal > 0 && value != null
      ? (value / portfolioTotal) * 100
      : position?.percent_of_account ?? null;

  const dayUp = (dayPct ?? 0) >= 0;
  const totalUp = (totalDollar ?? 0) >= 0;

  const serializeFn = useCallback(() => {
    if (!position) return null;
    return {
      type: 'portfolio-position',
      symbol: position.symbol,
      description: position.description || null,
      account: accountLabel || position.account_name || position.account_number || null,
      positionType: position.position_type || null,
      quantity: qty,
      avgCostBasis: position.avg_cost_basis ?? null,
      costBasisTotal: position.cost_basis_total ?? null,
      price,
      marketValue: value,
      weightPercent: weightPct != null ? Number(weightPct.toFixed(2)) : null,
      dayPnlDollar: dayDollar,
      dayPnlPercent: dayPct,
      totalPnlDollar: totalDollar,
      totalPnlPercent: totalPct,
    };
  }, [position, accountLabel, qty, price, value, weightPct, dayDollar, dayPct, totalDollar, totalPct]);

  const aiRef = useAISerializable(
    position ? `portfolio-inspector-${position.symbol}` : 'portfolio-inspector-empty',
    serializeFn,
  );

  if (!position) {
    return (
      <div className="surface-card rounded-xl h-full min-h-[460px] flex flex-col items-center justify-center p-8 text-center">
        <div className="h-12 w-12 rounded-2xl bg-primary/10 ring-1 ring-inset ring-primary/25 flex items-center justify-center mb-4">
          <Wallet className="h-5 w-5 text-primary" />
        </div>
        <h3 className="text-base font-semibold text-foreground tracking-tight">
          Select a holding to inspect
        </h3>
        <p className="text-xs text-muted-foreground mt-1.5 max-w-xs leading-relaxed">
          Click a position on the left — or use{' '}
          <kbd className="font-mono px-1 py-0.5 rounded bg-muted text-foreground text-[10px]">↑</kbd>{' '}
          <kbd className="font-mono px-1 py-0.5 rounded bg-muted text-foreground text-[10px]">↓</kbd>{' '}
          arrow keys — to view cost basis, P&amp;L telemetry, live charts, fundamentals, and AI analysis.
        </p>
      </div>
    );
  }

  return (
    <div
      ref={aiRef}
      key={`${position.account_number}:${position.symbol}`}
      data-testid="position-inspector"
      className="surface-card rounded-xl flex flex-col overflow-hidden animate-in fade-in duration-150"
    >
      {/* Hero Header */}
      <div className="px-5 pt-4 pb-3.5 border-b border-border/80 bg-gradient-to-b from-surface/70 to-transparent">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="font-mono text-2xl font-bold tracking-tight text-foreground leading-none">
                {position.symbol}
              </h2>
              {accountLabel && (
                <span className="text-[10.5px] font-medium px-2 py-0.5 rounded-md bg-secondary/90 text-muted-foreground border border-border/70">
                  {accountLabel}
                </span>
              )}
              {position.position_type && (
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-surface/80 text-muted-foreground border border-border/60">
                  {position.position_type}
                </span>
              )}
              {isTradeable && (
                <span
                  className="inline-flex items-center gap-1 text-[10px] font-mono text-muted-foreground"
                  title={hasLive ? 'Live quote connected' : 'Broker snapshot price'}
                >
                  <span
                    className={`inline-block h-1.5 w-1.5 rounded-full ${
                      hasLive ? 'bg-success shadow-[0_0_6px_hsl(var(--success)/0.7)]' : 'bg-muted-foreground/40'
                    }`}
                  />
                  {hasLive ? 'LIVE' : 'SNAPSHOT'}
                </span>
              )}
            </div>
            {position.description && (
              <p className="text-[13px] text-muted-foreground mt-1 truncate">
                {position.description}
              </p>
            )}
          </div>

          <div className="flex items-start gap-3">
            <div className="text-right">
              <div className="font-mono text-[26px] font-bold tabular-nums tracking-[-0.03em] leading-none text-foreground">
                {price != null ? fmtCurrency(price) : '—'}
              </div>
              {dayPct != null && isTradeable && (
                <div className="mt-1.5 flex items-center justify-end">
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold tabular-nums ${
                      dayUp
                        ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
                        : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25'
                    }`}
                  >
                    {dayUp ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
                    {fmtPct(dayPct, { signed: true })} today
                  </span>
                </div>
              )}
            </div>

            <div className="pt-0.5">
              <SendToAIButton
                componentId={`portfolio-inspector-${position.symbol}`}
                label={`Ask Nirvana AI about my ${position.symbol} position`}
              />
            </div>
          </div>
        </div>

        {/* Position Telemetry Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-3.5">
          <MetricTile
            label="Market Value"
            primary={value != null ? fmtCurrency(value) : '—'}
            secondary={weightPct != null ? `${weightPct.toFixed(1)}% weight` : null}
          />
          <MetricTile
            label="Shares · Avg Cost"
            primary={qty != null ? qty.toLocaleString(undefined, { maximumFractionDigits: 4 }) : '—'}
            secondary={
              position.avg_cost_basis != null
                ? `@ ${fmtCurrency(position.avg_cost_basis)}`
                : position.cost_basis_total != null
                  ? `Basis ${fmtCompact(position.cost_basis_total)}`
                  : null
            }
          />
          <MetricTile
            label="Day P&L"
            primary={dayDollar != null ? fmtDelta(dayDollar, fmtCompact) : '—'}
            secondary={dayPct != null ? fmtPct(dayPct, { signed: true }) : null}
            tone={dayDollar == null ? 'neutral' : dayDollar >= 0 ? 'positive' : 'negative'}
          />
          <MetricTile
            label="Unrealized P&L"
            primary={totalDollar != null ? fmtDelta(totalDollar, fmtCompact) : '—'}
            secondary={totalPct != null ? fmtPct(totalPct, { signed: true }) : null}
            tone={totalDollar == null ? 'neutral' : totalUp ? 'positive' : 'negative'}
          />
        </div>
      </div>

      {/* Non-tradeable Cash / Money Market state */}
      {!isTradeable ? (
        <div className="p-8 flex flex-col items-center justify-center text-center min-h-[280px]">
          <div className="h-11 w-11 rounded-2xl bg-secondary border border-border/80 flex items-center justify-center mb-3">
            <Banknote className="h-5 w-5 text-primary" />
          </div>
          <h3 className="text-sm font-semibold text-foreground">Cash &amp; Money Market Holding</h3>
          <p className="text-xs text-muted-foreground mt-1 max-w-sm leading-relaxed">
            This line item represents liquid cash or a money-market sweep position. Charts and equity filings are available on equity &amp; ETF holdings.
          </p>
        </div>
      ) : (
        <>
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
          <div className="p-4 flex-1 min-h-[340px]">
            {activeTab === 'chart' && (
              <div>
                {ohlcvLoading && !ohlcv ? (
                  <div className="h-[320px] rounded-xl bg-surface/60 border border-border/60 flex flex-col items-center justify-center gap-2">
                    <div className="h-5 w-5 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
                    <span className="text-xs text-muted-foreground font-mono">
                      Loading {position.symbol} chart…
                    </span>
                  </div>
                ) : (
                  <CandlestickChart symbol={position.symbol} ohlcv={ohlcv || []} />
                )}
              </div>
            )}

            {activeTab === 'research' && <ResearchPanel symbol={position.symbol} />}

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
                    No {activeTab} data available for {position.symbol}
                  </div>
                );
              }
              if (activeTab === 'fundamentals') return <Fundamentals data={tabData} />;
              if (activeTab === 'earnings') return <Earnings data={tabData} symbol={position.symbol} />;
              if (activeTab === 'insiders') return <InsiderTrades data={tabData} />;
              return null;
            })()}
          </div>
        </>
      )}
    </div>
  );
}

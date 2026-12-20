import StockRow from './StockRow';
import { fmtCompact, fmtDelta } from '../lib/format';

function BarCell({ value, suffix = '', decimals = 2 }) {
  if (value == null) return <span className="text-muted-foreground text-xs font-mono">—</span>;
  const positive = value >= 0;
  const pct = Math.min(100, (Math.abs(value) / 10) * 100);
  return (
    <span className="relative inline-block min-w-[60px] text-right px-1.5 py-0.5 rounded-md overflow-hidden">
      <span
        className={`absolute top-0 bottom-0 opacity-20 z-0 ${
          positive ? 'bg-success left-0' : 'bg-destructive right-0'
        }`}
        style={{ width: `${pct}%` }}
      />
      <span
        className={`relative z-10 font-semibold font-mono tabular-nums text-[11.5px] ${
          positive ? 'text-success' : 'text-destructive'
        }`}
      >
        {fmtDelta(value, (v) => `${v.toFixed(decimals)}${suffix}`)}
      </span>
    </span>
  );
}

function DollarBarCell({ value }) {
  if (value == null) return <span className="text-muted-foreground text-xs font-mono">—</span>;
  const positive = value >= 0;
  return (
    <span
      className={`font-mono tabular-nums text-[11.5px] font-medium ${
        positive ? 'text-success' : 'text-destructive'
      }`}
    >
      {fmtDelta(value, fmtCompact)}
    </span>
  );
}

export default function PortfolioRow({ position, liveQuote, isExpanded, onToggle, isTradeable }) {
  const hasLive = isTradeable && liveQuote;
  const qty = position.quantity || 0;

  let livePrice, liveValue, liveTodayDollar, liveTodayPct, liveTotalDollar, liveTotalPct;
  if (hasLive) {
    livePrice = liveQuote.price;
    liveValue = qty * livePrice;
    liveTodayDollar = qty * liveQuote.change;
    liveTodayPct = liveQuote.changePercent * 100;
    liveTotalDollar = position.cost_basis_total ? liveValue - position.cost_basis_total : null;
    liveTotalPct = position.cost_basis_total ? (liveTotalDollar / position.cost_basis_total) * 100 : null;
  }

  const displayPrice = hasLive ? livePrice : position.broker_price;
  const displayValue = hasLive ? liveValue : position.current_value;
  const displayTodayDollar = hasLive ? liveTodayDollar : position.today_gain_loss_dollar;
  const displayTodayPct = hasLive ? liveTodayPct : position.today_gain_loss_pct;
  const displayTotalDollar = hasLive ? liveTotalDollar : position.total_gain_loss_dollar;
  const displayTotalPct = hasLive ? liveTotalPct : position.total_gain_loss_pct;

  const dayPositive = (displayTodayPct ?? 0) >= 0;

  const stockItem = hasLive
    ? {
        symbol: position.symbol,
        quote: {
          price: liveQuote.price,
          change: liveQuote.change,
          change_percent: liveQuote.changePercent,
          volume: null,
        },
      }
    : {
        symbol: position.symbol,
        quote: {
          price: position.broker_price || 0,
          change: position.broker_price_change || 0,
          change_percent: 0,
          volume: null,
        },
      };

  return (
    <div className={isExpanded ? 'bg-primary/[0.04]' : ''}>
      <div
        onClick={isTradeable ? onToggle : undefined}
        className={`relative grid grid-cols-[minmax(90px,1fr)_2fr_84px_72px_84px_76px_76px_84px_76px_88px_72px_78px] items-center px-4 py-2.5 text-xs gap-1.5 transition-colors duration-fast
          ${isTradeable ? 'cursor-pointer hover:bg-accent/55' : 'opacity-65'}
          ${isExpanded ? 'bg-primary/[0.08]' : ''}
        `}
      >
        {/* Momentum left edge bar */}
        {isTradeable && (
          <span
            className={`absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-r-full ${
              isExpanded
                ? 'bg-primary'
                : dayPositive
                  ? 'bg-success/50'
                  : 'bg-destructive/50'
            }`}
          />
        )}

        {/* Symbol */}
        <div className="flex items-center gap-1.5 font-mono font-bold text-[12.5px] text-foreground truncate">
          {isTradeable && (
            <svg
              className={`w-3 h-3 shrink-0 transition-transform duration-fast text-muted-foreground ${
                isExpanded ? 'rotate-90 text-primary' : ''
              }`}
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
            </svg>
          )}
          <span className={`truncate ${isExpanded ? 'text-primary' : ''}`}>{position.symbol}</span>
        </div>

        {/* Description */}
        <div className="text-muted-foreground truncate text-[12px]">{position.description}</div>

        {/* Type */}
        <div className="text-muted-foreground truncate text-[11px]">{position.position_type}</div>

        {/* Qty */}
        <div className="text-right font-mono tabular-nums text-[12px]">
          {qty ? qty.toLocaleString(undefined, { maximumFractionDigits: 4 }) : '—'}
        </div>

        {/* Live Price */}
        <div className="text-right font-mono tabular-nums text-[12px] font-medium flex items-center justify-end gap-1.5">
          {displayPrice != null ? `$${displayPrice.toFixed(2)}` : '—'}
          {isTradeable && (
            <span
              className={`inline-block w-1.5 h-1.5 rounded-full shrink-0 ${
                hasLive ? 'bg-success shadow-[0_0_6px_hsl(var(--success)/0.7)]' : 'bg-muted-foreground/35'
              }`}
            />
          )}
        </div>

        {/* Day $ */}
        <div className="text-right"><DollarBarCell value={displayTodayDollar} /></div>

        {/* Day % */}
        <div className="text-right"><BarCell value={displayTodayPct} suffix="%" /></div>

        {/* Total $ */}
        <div className="text-right"><DollarBarCell value={displayTotalDollar} /></div>

        {/* Total % */}
        <div className="text-right"><BarCell value={displayTotalPct} suffix="%" /></div>

        {/* Value */}
        <div className="text-right font-mono tabular-nums font-semibold text-foreground text-[12px]">
          {displayValue != null ? `$${displayValue.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : '—'}
        </div>

        {/* % Acct */}
        <div className="text-right font-mono tabular-nums text-muted-foreground text-[11.5px]">
          {position.percent_of_account != null ? `${position.percent_of_account.toFixed(1)}%` : '—'}
        </div>

        {/* Avg Cost */}
        <div className="text-right font-mono tabular-nums text-muted-foreground text-[11.5px]">
          {position.avg_cost_basis != null ? `$${position.avg_cost_basis.toFixed(2)}` : '—'}
        </div>
      </div>

      {isExpanded && isTradeable && (
        <div className="p-3 bg-surface/60 border-t border-border/70">
          <StockRow
            item={stockItem}
            isExpanded={true}
            onToggle={() => {}}
            onRemove={() => {}}
          />
        </div>
      )}
    </div>
  );
}

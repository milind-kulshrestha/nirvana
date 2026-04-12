import StockRow from './StockRow';

/**
 * Color-coded value cell with background bar (reused from ETFDashboard pattern).
 */
function BarCell({ value, prefix = '', suffix = '', decimals = 2 }) {
  if (value == null) return <span className="text-muted-foreground text-xs">—</span>;
  const positive = value >= 0;
  const pct = Math.min(100, Math.abs(value) / 10 * 100); // normalize to ±10 range
  return (
    <span className="relative inline-block min-w-[56px] text-right px-1">
      <span
        className={`absolute top-0 h-full rounded opacity-20 z-0 ${positive ? 'bg-success left-0' : 'bg-destructive right-0'}`}
        style={{ width: `${pct}%` }}
      />
      <span className={`relative z-10 font-medium font-mono text-xs ${positive ? 'text-success' : 'text-destructive'}`}>
        {prefix}{positive ? '+' : ''}{value.toFixed(decimals)}{suffix}
      </span>
    </span>
  );
}

function DollarBarCell({ value, decimals = 0 }) {
  if (value == null) return <span className="text-muted-foreground text-xs">—</span>;
  const positive = value >= 0;
  const absVal = Math.abs(value);
  const formatted = absVal >= 1000
    ? `$${(absVal / 1000).toFixed(1)}k`
    : `$${absVal.toFixed(decimals)}`;
  return (
    <span className={`font-mono text-xs font-medium ${positive ? 'text-success' : 'text-destructive'}`}>
      {positive ? '+' : '-'}{formatted}
    </span>
  );
}

export default function PortfolioRow({ position, liveQuote, isExpanded, onToggle, isTradeable }) {
  const hasLive = isTradeable && liveQuote;
  const qty = position.quantity || 0;

  // Live-derived values
  let livePrice, liveValue, liveTodayDollar, liveTodayPct, liveTotalDollar, liveTotalPct;
  if (hasLive) {
    livePrice = liveQuote.price;
    liveValue = qty * livePrice;
    liveTodayDollar = qty * liveQuote.change;
    liveTodayPct = liveQuote.changePercent * 100;
    liveTotalDollar = position.cost_basis_total ? liveValue - position.cost_basis_total : null;
    liveTotalPct = position.cost_basis_total ? (liveTotalDollar / position.cost_basis_total) * 100 : null;
  }

  // Display values: prefer live, fall back to broker snapshot
  const displayPrice = hasLive ? livePrice : position.broker_price;
  const displayValue = hasLive ? liveValue : position.current_value;
  const displayTodayDollar = hasLive ? liveTodayDollar : position.today_gain_loss_dollar;
  const displayTodayPct = hasLive ? liveTodayPct : position.today_gain_loss_pct;
  const displayTotalDollar = hasLive ? liveTotalDollar : position.total_gain_loss_dollar;
  const displayTotalPct = hasLive ? liveTotalPct : position.total_gain_loss_pct;

  // Build a StockRow-compatible item for expansion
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
    <div className={`${isExpanded ? 'bg-card rounded-lg border border-primary' : ''}`}>
      {/* Collapsed row */}
      <div
        onClick={isTradeable ? onToggle : undefined}
        className={`grid grid-cols-[minmax(80px,1fr)_2fr_80px_70px_80px_70px_70px_80px_70px_80px_70px_70px] items-center px-3 py-2 text-xs gap-1
          ${isTradeable ? 'cursor-pointer hover:bg-muted/50' : 'opacity-60'}
          ${isExpanded ? 'border-b border-border' : 'border-b border-border/40'}
        `}
      >
        {/* Symbol */}
        <div className="flex items-center gap-1.5 font-medium text-foreground truncate">
          {isTradeable && (
            <svg
              className={`w-3 h-3 shrink-0 transition-transform duration-fast text-muted-foreground ${isExpanded ? 'rotate-90' : ''}`}
              fill="none" stroke="currentColor" viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
            </svg>
          )}
          <span className="truncate">{position.symbol}</span>
        </div>

        {/* Description */}
        <div className="text-muted-foreground truncate">{position.description}</div>

        {/* Type */}
        <div className="text-muted-foreground truncate">{position.position_type}</div>

        {/* Qty */}
        <div className="text-right font-mono">{qty ? qty.toLocaleString(undefined, { maximumFractionDigits: 4 }) : '—'}</div>

        {/* Live Price */}
        <div className="text-right font-mono flex items-center justify-end gap-1">
          {displayPrice != null ? `$${displayPrice.toFixed(2)}` : '—'}
          {isTradeable && (
            <span className={`inline-block w-1.5 h-1.5 rounded-full ${hasLive ? 'bg-success' : 'bg-muted-foreground/40'}`} />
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
        <div className="text-right font-mono">
          {displayValue != null ? `$${displayValue.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : '—'}
        </div>

        {/* % Acct */}
        <div className="text-right font-mono">
          {position.percent_of_account != null ? `${position.percent_of_account.toFixed(1)}%` : '—'}
        </div>

        {/* Avg Cost */}
        <div className="text-right font-mono">
          {position.avg_cost_basis != null ? `$${position.avg_cost_basis.toFixed(2)}` : '—'}
        </div>
      </div>

      {/* Expanded: full StockRow panel */}
      {isExpanded && isTradeable && (
        <div className="p-2">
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

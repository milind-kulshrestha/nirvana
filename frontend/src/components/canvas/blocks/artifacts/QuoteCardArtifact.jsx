import { formatFixed as fmt } from '@/components/blocks/formatNumber';

// Render the stocks(quote) envelope { data: { price, change, change_percent, symbol, ma_200, ... }, meta }.
export default function QuoteCardArtifact({ data }) {
  const d = data?.data || {};
  const meta = data?.meta;
  const change = d.change ?? 0;
  const up = change >= 0;
  const sign = up ? '+' : '';

  const aboveMa =
    d.ma_200 != null && d.price != null ? d.price >= d.ma_200 : null;

  return (
    <div className="surface-card relative rounded-xl overflow-hidden">
      {/* 2px momentum edge bar */}
      <div
        className={`absolute left-0 top-0 bottom-0 w-0.5 ${
          up ? 'bg-success' : 'bg-destructive'
        }`}
      />
      <div className="px-4 py-3.5 pl-5 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-mono text-sm font-bold tracking-[-0.01em] text-foreground">
            {d.symbol || 'Quote'}
          </span>
          {aboveMa != null && (
            <span
              className={`px-2 py-0.5 rounded-md font-mono text-[10.5px] font-semibold tabular-nums ${
                aboveMa
                  ? 'bg-success/12 text-success ring-1 ring-inset ring-success/25'
                  : 'bg-warning/12 text-warning ring-1 ring-inset ring-warning/25'
              }`}
            >
              {aboveMa ? 'Above' : 'Below'} 200-day MA ({fmt(d.ma_200)})
            </span>
          )}
        </div>

        <div className="flex items-baseline gap-3 flex-wrap">
          <div className="text-[26px] leading-tight font-bold font-mono tracking-[-0.03em] text-foreground tabular-nums">
            {fmt(d.price)}
          </div>
          <span
            className={`inline-flex items-center px-2 py-0.5 rounded-md font-mono text-xs font-semibold tabular-nums ${
              up
                ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
                : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25'
            }`}
          >
            {sign}
            {fmt(d.change)} ({sign}
            {fmt(d.change_percent)}%)
          </span>
        </div>

        {meta && (
          <div className="flex items-center gap-2 pt-1.5 border-t border-border/60 font-mono text-[10px] text-muted-foreground">
            {meta.is_stale && <span className="text-warning font-semibold uppercase">stale</span>}
            {meta.source && <span>{meta.source}</span>}
            {meta.as_of && <span>· as of {meta.as_of}</span>}
          </div>
        )}
      </div>
    </div>
  );
}

import { Card, CardContent } from '@/components/ui/card';

// Render a get_quote result: { data: { price, change, change_percent, symbol,
// ma_200, ... }, meta }.
function fmt(n, digits = 2) {
  if (n == null || Number.isNaN(n)) return '—';
  return Number(n).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export default function QuoteCardArtifact({ data }) {
  const q = data?.data ?? data ?? {};
  const meta = data?.meta;
  const change = q.change ?? 0;
  const changePct = q.change_percent ?? q.changePercent ?? 0;
  const up = change >= 0;
  const sign = up ? '+' : '';
  const tone = up ? 'text-success' : 'text-destructive';
  const ma200 = q.ma_200;
  const aboveMa = ma200 != null && q.price != null ? q.price >= ma200 : null;

  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-baseline justify-between">
          <span className="text-sm font-semibold tracking-tight">{q.symbol || '—'}</span>
          {meta?.is_stale && <span className="text-[10px] text-warning">stale</span>}
        </div>
        <div className="mt-1 flex items-baseline gap-2">
          <span className="text-2xl font-semibold tabular-nums">{fmt(q.price)}</span>
          <span className={`text-sm tabular-nums ${tone}`}>
            {sign}{fmt(change)} ({sign}{fmt(changePct)}%)
          </span>
        </div>
        {ma200 != null && (
          <div className="mt-2 text-xs text-muted-foreground">
            200-day MA: <span className="tabular-nums">{fmt(ma200)}</span>
            {aboveMa != null && (
              <span className={`ml-1.5 ${aboveMa ? 'text-success' : 'text-destructive'}`}>
                {aboveMa ? 'above' : 'below'}
              </span>
            )}
          </div>
        )}
        {meta?.source && (
          <div className="mt-2 text-[10px] text-muted-foreground/80">source: {meta.source}</div>
        )}
      </CardContent>
    </Card>
  );
}

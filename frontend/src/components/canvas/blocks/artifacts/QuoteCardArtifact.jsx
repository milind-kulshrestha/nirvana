import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

function fmt(value, digits = 2) {
  if (value == null || Number.isNaN(value)) return '—';
  return Number(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

// Render the get_quote envelope { data: { price, change, change_percent, symbol, ma_200, ... }, meta }.
export default function QuoteCardArtifact({ data }) {
  const d = data?.data || {};
  const meta = data?.meta;
  const change = d.change ?? 0;
  const up = change >= 0;
  const color = up ? 'text-success' : 'text-destructive';
  const sign = up ? '+' : '';

  const aboveMa =
    d.ma_200 != null && d.price != null ? d.price >= d.ma_200 : null;

  return (
    <Card className="bg-card border-border">
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-semibold text-foreground">
          {d.symbol || 'Quote'}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-1">
        <div className="text-2xl font-semibold text-foreground tabular-nums">
          {fmt(d.price)}
        </div>
        <div className={`text-sm font-medium tabular-nums ${color}`}>
          {sign}
          {fmt(d.change)} ({sign}
          {fmt(d.change_percent)}%)
        </div>
        {aboveMa != null && (
          <div className="text-[11px] text-muted-foreground">
            {aboveMa ? 'Above' : 'Below'} 200-day MA ({fmt(d.ma_200)})
          </div>
        )}
        {meta && (
          <div className="flex items-center gap-2 pt-1 text-[10px] text-muted-foreground">
            {meta.is_stale && <span className="text-warning">stale</span>}
            {meta.source && <span>{meta.source}</span>}
            {meta.as_of && <span>· as of {meta.as_of}</span>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

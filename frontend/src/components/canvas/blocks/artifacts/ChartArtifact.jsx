import CandlestickChart from '@/components/CandlestickChart';

// Normalize get_price_history's envelope into a row array + symbol.
//   { data: { symbol, data: [{date, close}], count }, meta }
// Rows are close-only (no OHLC/volume), so we render an area series via the
// shared CandlestickChart rather than an empty candlestick.
function normalize(data) {
  const inner = data?.data;
  if (Array.isArray(inner?.data)) {
    return { rows: inner.data, symbol: inner.symbol };
  }
  if (Array.isArray(inner)) {
    return { rows: inner, symbol: data?.symbol };
  }
  if (Array.isArray(data)) {
    return { rows: data, symbol: undefined };
  }
  return { rows: [], symbol: undefined };
}

export default function ChartArtifact({ data }) {
  const { rows, symbol } = normalize(data);
  const meta = data?.meta;

  if (!rows.length) {
    return <div className="text-xs text-muted-foreground">No price data to chart.</div>;
  }

  return (
    <div className="space-y-1.5">
      <CandlestickChart symbol={symbol} ohlcv={rows} defaultType="area" />
      {meta && (meta.source || meta.as_of) && (
        <div className="flex items-center gap-2 text-[10px] text-muted-foreground/80">
          {meta.source && <span>source: {meta.source}</span>}
          {meta.as_of && <span>as of {new Date(meta.as_of).toLocaleString()}</span>}
          {meta.is_stale && <span className="text-warning">stale</span>}
        </div>
      )}
    </div>
  );
}

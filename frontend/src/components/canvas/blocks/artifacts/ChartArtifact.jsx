import CandlestickChart from '@/components/CandlestickChart';

// Normalize price-history output to a row array + symbol. get_price_history returns
// { data: { symbol, data: [{date, close}], count }, meta }; also tolerate { data: rows }.
function normalize(data) {
  const inner = data?.data;
  if (inner && Array.isArray(inner.data)) {
    return { rows: inner.data, symbol: inner.symbol || '' };
  }
  if (Array.isArray(inner)) {
    return { rows: inner, symbol: data?.symbol || '' };
  }
  if (Array.isArray(data?.rows)) {
    return { rows: data.rows, symbol: data?.symbol || '' };
  }
  return { rows: [], symbol: '' };
}

export default function ChartArtifact({ data }) {
  const { rows, symbol } = normalize(data);

  if (!rows.length) {
    return <div className="text-xs text-muted-foreground italic py-2">No data to chart.</div>;
  }

  // Price-history rows are close-only — render an area series, not empty candles.
  return (
    <div className="surface-card rounded-xl p-2.5 overflow-hidden">
      <CandlestickChart symbol={symbol} ohlcv={rows} defaultType="area" />
    </div>
  );
}

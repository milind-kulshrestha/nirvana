import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { createChart, CandlestickSeries, LineSeries, AreaSeries, HistogramSeries } from 'lightweight-charts';
import { useAISerializable } from '../hooks/useAISerializable';
import useThemeStore from '../stores/themeStore';
import SendToAIButton from './SendToAIButton';

const CHART_TYPES = [
  { key: 'candlestick', label: 'Candles' },
  { key: 'area', label: 'Area' },
  { key: 'line', label: 'Line' },
];

const TIMEFRAMES = [
  { key: '1M', label: '1M', days: 30 },
  { key: '3M', label: '3M', days: 90 },
  { key: '6M', label: '6M', days: 180 },
  { key: 'YTD', label: 'YTD', days: null },
  { key: '1Y', label: '1Y', days: 365 },
];

function cssVar(name, fallback, alpha) {
  if (typeof window === 'undefined') return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  if (!v) return fallback;
  return alpha != null ? `hsl(${v} / ${alpha})` : `hsl(${v})`;
}

function sliceByTimeframe(ohlcv, tf) {
  if (!ohlcv?.length || tf === '1Y') return ohlcv || [];
  const lastDateStr = ohlcv[ohlcv.length - 1]?.date;
  const lastDate = lastDateStr ? new Date(lastDateStr) : new Date();
  let cutoff;
  if (tf === 'YTD') {
    cutoff = new Date(lastDate.getFullYear(), 0, 1);
  } else {
    const def = TIMEFRAMES.find((t) => t.key === tf);
    cutoff = new Date(lastDate.getTime() - (def?.days || 365) * 86400 * 1000);
  }
  const filtered = ohlcv.filter((d) => new Date(d.date) >= cutoff);
  return filtered.length >= 2 ? filtered : ohlcv;
}

export default function CandlestickChart({ symbol, ohlcv, defaultType = 'candlestick' }) {
  const chartContainerRef = useRef(null);
  const chartRef = useRef(null);
  const [chartType, setChartType] = useState(defaultType);
  const [timeframe, setTimeframe] = useState('6M');
  const themeMode = useThemeStore((s) => s.mode);

  const visibleData = useMemo(() => sliceByTimeframe(ohlcv, timeframe), [ohlcv, timeframe]);

  const rangeStats = useMemo(() => {
    if (!visibleData?.length) return null;
    const first = visibleData[0]?.close;
    const last = visibleData[visibleData.length - 1]?.close;
    if (first == null || last == null || first === 0) return null;
    const pct = ((last - first) / first) * 100;
    const high = Math.max(...visibleData.map((d) => d.high ?? d.close));
    const low = Math.min(...visibleData.map((d) => d.low ?? d.close));
    return { pct, high, low };
  }, [visibleData]);

  const serializeFn = useCallback(() => {
    if (!ohlcv || ohlcv.length === 0) return { type: 'candlestick-chart', symbol, dataPoints: 0 };
    const closes = ohlcv.map((d) => d.close);
    return {
      type: 'candlestick-chart',
      symbol,
      timeframe,
      dataPoints: ohlcv.length,
      dateRange: { start: ohlcv[0]?.date, end: ohlcv[ohlcv.length - 1]?.date },
      priceRange: { min: Math.min(...closes), max: Math.max(...closes) },
      startPrice: ohlcv[0]?.close,
      endPrice: ohlcv[ohlcv.length - 1]?.close,
      changePercent: ohlcv[0]?.close
        ? (((ohlcv[ohlcv.length - 1]?.close - ohlcv[0]?.close) / ohlcv[0]?.close) * 100).toFixed(2)
        : null,
    };
  }, [symbol, ohlcv, timeframe]);

  const aiRef = useAISerializable(`chart-${symbol}`, serializeFn);

  useEffect(() => {
    if (!chartContainerRef.current || !visibleData || visibleData.length === 0) return;

    const container = chartContainerRef.current;

    const gridColor = cssVar('--border', 'rgba(128, 128, 128, 0.2)', 0.45);
    const axisBorder = cssVar('--border', 'rgba(128, 128, 128, 0.35)', 0.75);
    const textColor = cssVar('--muted-foreground', '#8492a6');
    const upColor = cssVar('--success', '#22d395');
    const downColor = cssVar('--destructive', '#f44e6a');
    const accentColor = cssVar('--primary', '#f59e0b');
    const crosshairColor = cssVar('--primary', 'rgba(245, 158, 11, 0.55)', 0.55);
    const upFill = cssVar('--success', 'rgba(34, 211, 149, 0.22)', 0.22);
    const downFill = cssVar('--destructive', 'rgba(244, 78, 106, 0.22)', 0.22);

    const chart = createChart(container, {
      width: container.clientWidth,
      height: 330,
      layout: {
        background: { color: 'transparent' },
        textColor,
        fontSize: 11,
        fontFamily: '"JetBrains Mono", "SF Mono", ui-monospace, monospace',
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: 0,
        vertLine: {
          color: crosshairColor,
          width: 1,
          style: 2,
          labelBackgroundColor: accentColor,
        },
        horzLine: {
          color: crosshairColor,
          width: 1,
          style: 2,
          labelBackgroundColor: accentColor,
        },
      },
      rightPriceScale: {
        borderColor: axisBorder,
      },
      timeScale: {
        borderColor: axisBorder,
        timeVisible: false,
      },
    });

    chartRef.current = chart;

    const candleData = visibleData
      .filter((d) => d.open != null && d.high != null && d.low != null)
      .map((d) => ({
        time: d.date,
        open: d.open,
        high: d.high,
        low: d.low,
        close: d.close,
      }));

    const lineData = visibleData.map((d) => ({
      time: d.date,
      value: d.close,
    }));

    const rangeUp = (rangeStats?.pct ?? 0) >= 0;
    const areaLineColor = rangeUp ? upColor : downColor;

    if (chartType === 'candlestick') {
      const series = chart.addSeries(CandlestickSeries, {
        upColor,
        downColor,
        borderUpColor: upColor,
        borderDownColor: downColor,
        wickUpColor: upColor,
        wickDownColor: downColor,
      });
      series.setData(candleData);
    } else if (chartType === 'line') {
      const series = chart.addSeries(LineSeries, {
        color: accentColor,
        lineWidth: 2,
      });
      series.setData(lineData);
    } else if (chartType === 'area') {
      const series = chart.addSeries(AreaSeries, {
        topColor: cssVar(rangeUp ? '--success' : '--destructive', 'rgba(34, 211, 149, 0.28)', 0.28),
        bottomColor: cssVar(rangeUp ? '--success' : '--destructive', 'rgba(34, 211, 149, 0.01)', 0.01),
        lineColor: areaLineColor,
        lineWidth: 2,
      });
      series.setData(lineData);
    }

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });

    const volumeData = visibleData
      .filter((d) => d.volume != null)
      .map((d) => ({
        time: d.date,
        value: d.volume,
        color: d.close >= d.open ? upFill : downFill,
      }));

    volumeSeries.setData(volumeData);
    chart.timeScale().fitContent();

    const handleResize = () => {
      if (chartContainerRef.current) {
        chart.applyOptions({ width: chartContainerRef.current.clientWidth });
      }
    };
    const resizeObserver = new ResizeObserver(handleResize);
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [visibleData, chartType, themeMode, rangeStats?.pct]);

  if (!ohlcv || ohlcv.length === 0) {
    return (
      <div className="rounded-xl bg-surface/50 border border-dashed border-border p-5">
        <div className="flex items-center justify-center h-64 text-xs text-muted-foreground">
          No chart data available for {symbol}
        </div>
      </div>
    );
  }

  return (
    <div ref={aiRef} className="rounded-xl bg-surface/55 border border-border/75 p-3.5">
      {/* Chart Control Bar */}
      <div className="mb-3 flex items-center justify-between gap-2 flex-wrap">
        {/* Timeframe Selector + Range Return */}
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="inline-flex items-center gap-0.5 bg-secondary/80 border border-border/70 rounded-lg p-0.5">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf.key}
                type="button"
                onClick={() => setTimeframe(tf.key)}
                className={`px-2 py-1 rounded-md text-[11px] font-mono font-medium transition-colors duration-fast ${
                  timeframe === tf.key
                    ? 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/25 font-semibold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {tf.label}
              </button>
            ))}
          </div>

          {rangeStats && (
            <div className="flex items-center gap-2 text-[11px] font-mono tabular-nums">
              <span
                className={`font-semibold ${
                  rangeStats.pct >= 0 ? 'text-success' : 'text-destructive'
                }`}
              >
                {rangeStats.pct >= 0 ? '+' : ''}
                {rangeStats.pct.toFixed(2)}% ({timeframe})
              </span>
              <span className="hidden sm:inline text-muted-foreground/80">
                H ${rangeStats.high.toFixed(2)} · L ${rangeStats.low.toFixed(2)}
              </span>
            </div>
          )}
        </div>

        {/* Chart Type Selector + Ask AI */}
        <div className="flex items-center gap-2">
          <div className="inline-flex gap-0.5 bg-secondary/80 border border-border/70 rounded-lg p-0.5">
            {CHART_TYPES.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => setChartType(t.key)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors duration-fast ${
                  chartType === t.key
                    ? 'bg-card text-foreground shadow-sm border border-border/70'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <SendToAIButton componentId={`chart-${symbol}`} label={`Ask AI about ${symbol} chart`} />
        </div>
      </div>

      <div ref={chartContainerRef} className="w-full" />

      <div className="mt-2 flex items-center justify-between text-[10px] text-muted-foreground/70">
        <span className="font-mono">Scroll to zoom · Drag to pan</span>
        <a
          href="https://www.tradingview.com/"
          target="_blank"
          rel="noopener noreferrer"
          className="hover:text-foreground transition-colors duration-fast"
        >
          Charting by TradingView
        </a>
      </div>
    </div>
  );
}

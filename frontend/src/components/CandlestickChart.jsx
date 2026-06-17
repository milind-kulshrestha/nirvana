import { useState, useEffect, useRef, useCallback } from 'react';
import { createChart, CandlestickSeries, LineSeries, AreaSeries, HistogramSeries } from 'lightweight-charts';
import { useAISerializable } from '../hooks/useAISerializable';
import useThemeStore from '../stores/themeStore';
import SendToAIButton from './SendToAIButton';

const CHART_TYPES = [
  { key: 'candlestick', label: 'Candles' },
  { key: 'line', label: 'Line' },
  { key: 'area', label: 'Area' },
];

// Resolve a theme CSS variable (stored as raw HSL components, e.g. "0 0% 91%")
// into a concrete color string lightweight-charts can paint. Re-read on each
// chart build so candles track the active light/dark theme.
function cssVar(name, fallback, alpha) {
  if (typeof window === 'undefined') return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  if (!v) return fallback;
  return alpha != null ? `hsl(${v} / ${alpha})` : `hsl(${v})`;
}

export default function CandlestickChart({ symbol, ohlcv, defaultType = 'candlestick' }) {
  const chartContainerRef = useRef(null);
  const chartRef = useRef(null);
  const [chartType, setChartType] = useState(defaultType);
  // Re-create the chart when the theme flips so colors stay in sync.
  const themeMode = useThemeStore((s) => s.mode);

  const serializeFn = useCallback(() => {
    if (!ohlcv || ohlcv.length === 0) return { type: 'candlestick-chart', symbol, dataPoints: 0 };
    const closes = ohlcv.map((d) => d.close);
    return {
      type: 'candlestick-chart',
      symbol,
      dataPoints: ohlcv.length,
      dateRange: { start: ohlcv[0]?.date, end: ohlcv[ohlcv.length - 1]?.date },
      priceRange: { min: Math.min(...closes), max: Math.max(...closes) },
      startPrice: ohlcv[0]?.close,
      endPrice: ohlcv[ohlcv.length - 1]?.close,
      changePercent: ohlcv[0]?.close
        ? (((ohlcv[ohlcv.length - 1]?.close - ohlcv[0]?.close) / ohlcv[0]?.close) * 100).toFixed(2)
        : null,
    };
  }, [symbol, ohlcv]);

  const aiRef = useAISerializable(`chart-${symbol}`, serializeFn);

  useEffect(() => {
    if (!chartContainerRef.current || !ohlcv || ohlcv.length === 0) return;

    const container = chartContainerRef.current;

    // Theme-aware palette, resolved from the active CSS variables.
    const gridColor = cssVar('--border', '#e8e8e8');
    const textColor = cssVar('--muted-foreground', '#7a7a7a');
    const upColor = cssVar('--success', '#34c759');
    const downColor = cssVar('--destructive', '#ff3b30');
    const accentColor = cssVar('--primary', '#0071e3');
    const upFill = cssVar('--success', 'rgba(52, 199, 89, 0.3)', 0.3);
    const downFill = cssVar('--destructive', 'rgba(255, 59, 48, 0.3)', 0.3);

    const chart = createChart(container, {
      width: container.clientWidth,
      height: 320,
      layout: {
        background: { color: 'transparent' },
        textColor,
        fontSize: 12,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: 0,
      },
      rightPriceScale: {
        borderColor: gridColor,
      },
      timeScale: {
        borderColor: gridColor,
        timeVisible: false,
      },
    });

    chartRef.current = chart;

    const candleData = ohlcv
      .filter((d) => d.open != null && d.high != null && d.low != null)
      .map((d) => ({
        time: d.date,
        open: d.open,
        high: d.high,
        low: d.low,
        close: d.close,
      }));

    const lineData = ohlcv.map((d) => ({
      time: d.date,
      value: d.close,
    }));

    // Add price series based on chart type
    if (chartType === 'candlestick') {
      const series = chart.addSeries(CandlestickSeries, {
        upColor: upColor,
        downColor: downColor,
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
        topColor: cssVar('--primary', 'rgba(0, 113, 227, 0.3)', 0.3),
        bottomColor: cssVar('--primary', 'rgba(0, 113, 227, 0.05)', 0.05),
        lineColor: accentColor,
        lineWidth: 2,
      });
      series.setData(lineData);
    }

    // Volume histogram series
    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    const volumeData = ohlcv
      .filter((d) => d.volume != null)
      .map((d) => ({
        time: d.date,
        value: d.volume,
        color: d.close >= d.open ? upFill : downFill,
      }));

    volumeSeries.setData(volumeData);

    chart.timeScale().fitContent();

    // Handle resize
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
  }, [ohlcv, chartType, themeMode]);

  if (!ohlcv || ohlcv.length === 0) {
    return (
      <div className="bg-card rounded-lg p-4">
        <h3 className="text-lg font-semibold text-foreground mb-4">{symbol} Chart</h3>
        <div className="flex items-center justify-center h-64">
          <div className="text-muted-foreground">No chart data available</div>
        </div>
      </div>
    );
  }

  return (
    <div ref={aiRef} className="bg-card rounded-lg p-4">
      <div className="mb-4 flex items-start justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">{symbol}</h3>
          <p className="text-sm text-muted-foreground">1-Year OHLCV</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex gap-0.5 bg-muted rounded-lg p-0.5">
            {CHART_TYPES.map((t) => (
              <button
                key={t.key}
                onClick={() => setChartType(t.key)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors duration-fast ${
                  chartType === t.key
                    ? 'bg-background shadow-sm text-foreground'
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

      <div ref={chartContainerRef} />

      <div className="mt-2 text-right">
        <a
          href="https://www.tradingview.com/"
          target="_blank"
          rel="noopener noreferrer"
          className="text-[10px] text-muted-foreground hover:text-foreground transition-colors duration-fast"
        >
          Charting by TradingView
        </a>
      </div>
    </div>
  );
}

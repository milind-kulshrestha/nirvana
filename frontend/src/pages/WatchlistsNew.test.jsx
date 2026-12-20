import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

// Ensure localStorage has getItem/setItem before chatStore evaluates at module load
vi.hoisted(() => {
  if (typeof globalThis.localStorage?.getItem !== 'function') {
    const store = new Map();
    globalThis.localStorage = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
      clear: () => store.clear(),
    };
  }
});

// Mock lightweight-charts so jsdom doesn't need canvas/ResizeObserver internals
vi.mock('lightweight-charts', () => ({
  createChart: () => ({
    addSeries: () => ({ setData: vi.fn() }),
    priceScale: () => ({ applyOptions: vi.fn() }),
    timeScale: () => ({ fitContent: vi.fn() }),
    applyOptions: vi.fn(),
    remove: vi.fn(),
  }),
  CandlestickSeries: 'CandlestickSeries',
  LineSeries: 'LineSeries',
  AreaSeries: 'AreaSeries',
  HistogramSeries: 'HistogramSeries',
}));

import WatchlistsNew from './WatchlistsNew';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MOCK_WATCHLISTS = [
  { id: 1, name: 'AI Core', items_count: 2, created_at: '2026-01-01T00:00:00Z' },
];

const MOCK_ITEMS = [
  { id: 10, symbol: 'NVDA' },
  { id: 11, symbol: 'AAPL' },
];

const MOCK_QUOTES = {
  NVDA: {
    symbol: 'NVDA',
    name: 'NVIDIA Corp.',
    ma_200: 110.0,
    quote: { price: 142.5, change: 6.2, change_percent: 4.55, volume: 45200000 },
    performance: {
      one_day_return: 4.55,
      one_week_return: 8.1,
      one_month_return: 15.2,
      three_month_return: 24.4,
      ytd_return: 31.0,
      one_year_return: 98.4,
    },
    ohlcv: [
      { date: '2026-01-02', open: 130, high: 135, low: 129, close: 134, volume: 1000000 },
      { date: '2026-01-03', open: 134, high: 143, low: 133, close: 142.5, volume: 1200000 },
    ],
  },
  AAPL: {
    symbol: 'AAPL',
    name: 'Apple Inc.',
    ma_200: 215.0,
    quote: { price: 205.25, change: -2.15, change_percent: -1.04, volume: 32100000 },
    performance: {
      one_day_return: -1.04,
      one_week_return: -2.4,
    },
    ohlcv: [
      { date: '2026-01-02', open: 208, high: 209, low: 206, close: 207.4, volume: 900000 },
      { date: '2026-01-03', open: 207, high: 207.5, low: 204, close: 205.25, volume: 850000 },
    ],
  },
};

describe('WatchlistsNew Split-Pane Command Deck', () => {
  let container;
  let root;

  beforeEach(() => {
    globalThis.ResizeObserver = class {
      observe() {}
      disconnect() {}
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
        const s = String(url);
        if (s.endsWith('/api/watchlists')) {
          return { ok: true, json: async () => MOCK_WATCHLISTS };
        }
        if (s.endsWith('/api/watchlists/1/items')) {
          return { ok: true, json: async () => MOCK_ITEMS };
        }
        for (const sym of Object.keys(MOCK_QUOTES)) {
          if (s.includes(`/api/securities/${sym}`)) {
            return { ok: true, json: async () => MOCK_QUOTES[sym] };
          }
        }
        return { ok: false, json: async () => ({}) };
      })
    );
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.restoreAllMocks();
  });

  it('renders MarketPulseStrip, auto-selects top mover in Inspector, and switches to Boards view', async () => {
    await act(async () => {
      root.render(
        <MemoryRouter>
          <WatchlistsNew />
        </MemoryRouter>
      );
    });
    // Flush async quote & ohlcv effects
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });

    const text = container.textContent;
    expect(text).toContain('Watchlists');
    expect(text).toContain('Session Breadth');
    expect(text).toContain('Above 200-Day MA');
    // Top mover NVDA should be auto-selected in the Inspector
    expect(text).toContain('NVIDIA Corp.');
    expect(text).toContain('$142.50');
    expect(text).toContain('Ask AI');

    // Keyboard ArrowDown switches inspector to AAPL
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    });
    expect(container.textContent).toContain('Apple Inc.');

    // Toggle to Boards mode
    const boardsBtn = [...container.querySelectorAll('button')].find((b) =>
      b.textContent.includes('Boards')
    );
    expect(boardsBtn).toBeTruthy();
    await act(async () => {
      boardsBtn.click();
    });
    expect(container.textContent).toContain('Open in Deck');
  });
});

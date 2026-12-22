import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import MarketRadar from './MarketRadar';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const SNAPSHOT = {
  as_of: '2026-09-26T12:00:00+00:00',
  regime: {
    regime: 'risk-on',
    score: 72,
    components: [
      { key: 'vix', label: 'VIX', value: 14.2, contribution: 8, stale: false },
      { key: 'breadth', label: 'Breadth', value: null, contribution: null, stale: true },
    ],
  },
  tiles: [
    { symbol: '^GSPC', price: 5712.5, change_percent: 0.42, stale: false, sparkline: [0.1, 0.4, 0.7, 1.0] },
    { symbol: 'GC=F', price: 2650.1, change_percent: -1.1, stale: true },
    { symbol: 'CL=F', error: 'provider down' },
  ],
  sectors: [
    { symbol: 'XLK', name: 'Technology', price: 235.4, change_percent: 1.85, stale: false },
    { symbol: 'XLE', name: 'Energy', price: 89.2, change_percent: -0.92, stale: false },
    { symbol: 'XLF', name: 'Financials', error: 'timeout' },
  ],
  holdings_news: [
    {
      id: 1,
      title: 'Apple beats estimates',
      link: 'https://x/1',
      source: 'Reuters',
      tier: 1,
      symbols: ['AAPL'],
      published_at: new Date(Date.now() - 2 * 3600 * 1000).toISOString(),
    },
  ],
  convergence: [
    { subject: 'NVDA', convergence_score: 81, signal_count: 3, signal_types: ['insider', 'momentum'] },
  ],
  errors: {},
};

function stubSnapshot(body) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve({ ok: true, json: async () => body })),
  );
}

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <MarketRadar />
      </MemoryRouter>,
    );
  });
  return {
    container,
    unmount: () =>
      act(async () => {
        root.unmount();
        container.remove();
      }),
  };
}

describe('MarketRadar', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  describe('with a full snapshot', () => {
    beforeEach(() => stubSnapshot(SNAPSHOT));

    it('fetches the snapshot on mount', async () => {
      const { unmount } = await mount();
      expect(String(fetch.mock.calls[0][0])).toContain('/api/radar/snapshot');
      await unmount();
    });

    it('renders the regime score, label and components', async () => {
      const { container, unmount } = await mount();
      const regime = container.querySelector('[data-testid="radar-regime"]');
      expect(regime.textContent).toContain('72');
      expect(regime.textContent).toContain('risk-on');
      expect(regime.textContent).toContain('VIX');
      expect(regime.textContent).toContain('Breadth');
      await unmount();
    });

    it('marks a stale regime component', async () => {
      const { container, unmount } = await mount();
      const rows = [...container.querySelectorAll('[data-testid="regime-component"]')];
      const breadth = rows.find((r) => r.textContent.includes('Breadth'));
      const vix = rows.find((r) => r.textContent.includes('VIX'));
      expect(breadth.textContent.toLowerCase()).toContain('stale');
      expect(vix.textContent.toLowerCase()).not.toContain('stale');
      await unmount();
    });

    it('renders tiles with formatted % change, sparkline, stale and error states', async () => {
      const { container, unmount } = await mount();
      const tilesEl = container.querySelector('[data-testid="radar-tiles"]');
      const tiles = tilesEl.textContent;
      expect(tiles).toContain('+0.42%');
      expect(tiles).toContain('-1.10%');
      expect(tiles.toLowerCase()).toContain('stale');
      expect(tiles).toContain('Unavailable');
      expect(tilesEl.querySelectorAll('svg').length).toBeGreaterThanOrEqual(1);
      await unmount();
    });

    it('renders the sector heatmap with breadth and per-sector error fallback', async () => {
      const { container, unmount } = await mount();
      const sectors = container.querySelector('[data-testid="radar-sectors"]');
      expect(sectors).toBeTruthy();
      expect(sectors.textContent).toContain('XLK');
      expect(sectors.textContent).toContain('Technology');
      expect(sectors.textContent).toContain('+1.85%');
      expect(sectors.textContent).toContain('XLE');
      expect(sectors.textContent).toContain('-0.92%');
      expect(sectors.textContent).toContain('1↑');
      expect(sectors.textContent).toContain('1↓');
      expect(sectors.querySelector('[data-testid="sector-tile-XLF"]').textContent).toContain('Unavailable');
      await unmount();
    });

    it('renders holdings news and convergence', async () => {
      const { container, unmount } = await mount();
      const news = container.querySelector('[data-testid="radar-news"]').textContent;
      expect(news).toContain('Apple beats estimates');
      expect(news).toContain('Reuters');
      expect(news).toContain('AAPL');
      expect(news).toContain('2h ago');
      const conv = container.querySelector('[data-testid="radar-convergence"]').textContent;
      expect(conv).toContain('NVDA');
      expect(conv).toContain('81');
      await unmount();
    });
  });

  it('shows empty states for no news and no convergence and renders recent signals fallback', async () => {
    stubSnapshot({
      ...SNAPSHOT,
      holdings_news: [],
      convergence: [],
      recent_signals: [
        { id: 40, subject: 'MU', signal_type: 'earnings', score: 90, run_date: '2026-12-18', why_now: 'Strong guide' },
      ],
    });
    const { container, unmount } = await mount();
    expect(container.textContent).toContain('No headlines on your holdings in the last 36h');
    expect(container.textContent).toContain('No converging signals');
    expect(container.textContent).toContain('MU');
    expect(container.textContent).toContain('Strong guide');
    await unmount();
  });

  it('shows a per-section error when a leg failed', async () => {
    stubSnapshot({
      ...SNAPSHOT,
      regime: null,
      convergence: [],
      errors: { regime: 'boom', convergence: 'boom' },
    });
    const { container, unmount } = await mount();
    const regime = container.querySelector('[data-testid="radar-regime"]').textContent;
    expect(regime).toContain("Couldn't load");
    const conv = container.querySelector('[data-testid="radar-convergence"]').textContent;
    expect(conv).toContain("Couldn't load");
    expect(conv).not.toContain('No converging signals');
    // Healthy legs still render.
    expect(container.textContent).toContain('Apple beats estimates');
    await unmount();
  });

  it('refreshes hourly', async () => {
    vi.useFakeTimers();
    stubSnapshot(SNAPSHOT);
    const { unmount } = await mount();
    expect(fetch).toHaveBeenCalledTimes(1);
    await act(async () => {
      vi.advanceTimersByTime(60 * 60 * 1000);
    });
    expect(fetch).toHaveBeenCalledTimes(2);
    await unmount();
  });
});

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import PredictionMarkets from './PredictionMarkets';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MARKETS = {
  markets: [
    {
      platform: 'polymarket',
      market_id: '512329',
      question: 'Will the Fed cut rates in September?',
      status: 'active',
      yes_mid: 0.65,
      yes_spread: 0.02,
      volume_24h: 2345.6,
      days_until_close: 85,
      url: 'https://polymarket.com/market/fed-cut-september',
    },
  ],
};

const ARB = {
  opportunities: [
    {
      scan_id: 7,
      buy_platform: 'polymarket',
      sell_platform: 'kalshi',
      buy_question: 'Fed cut?',
      sell_question: 'Fed cut in Sep?',
      buy_price: 0.62,
      sell_price: 0.68,
      profit_pct: 6.0,
      liquidity_score: 0.8,
      match_similarity: 0.9,
      is_actionable: true,
    },
  ],
};

function makeFetch({ markets = MARKETS, arb = ARB, searchOk = true } = {}) {
  return vi.fn((url, opts = {}) => {
    const u = String(url);
    const method = (opts.method || 'GET').toUpperCase();
    if (u.includes('/api/prediction-markets/search')) {
      return Promise.resolve({ ok: searchOk, status: searchOk ? 200 : 502, json: async () => markets });
    }
    if (u.includes('/api/prediction-markets/arbitrage/scan') && method === 'POST') {
      return Promise.resolve({ ok: true, json: async () => arb });
    }
    if (u.includes('/api/prediction-markets/arbitrage')) {
      return Promise.resolve({ ok: true, json: async () => arb });
    }
    return Promise.resolve({ ok: true, json: async () => ({}) });
  });
}

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <PredictionMarkets />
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

function buttonByText(container, text) {
  return [...container.querySelectorAll('button')].find(
    (b) => b.textContent.trim().toLowerCase() === text.toLowerCase(),
  );
}

describe('PredictionMarkets', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', makeFetch());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('fetches markets and the latest arbitrage scan on mount', async () => {
    const { unmount } = await mount();
    const urls = fetch.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.includes('/api/prediction-markets/search'))).toBe(true);
    expect(urls.some((u) => u.match(/\/api\/prediction-markets\/arbitrage$/))).toBe(true);
    await unmount();
  });

  it('renders a market row with platform, question, and YES price', async () => {
    const { container, unmount } = await mount();
    const text = container.textContent;
    expect(text).toContain('Will the Fed cut rates in September?');
    expect(text.toLowerCase()).toContain('polymarket');
    expect(text).toContain('65'); // yes_mid rendered as a percent
    await unmount();
  });

  it('renders an arbitrage row with profit % and an actionable badge', async () => {
    const { container, unmount } = await mount();
    const text = container.textContent;
    expect(text).toContain('6.00%'); // profit_pct via fmtPct
    expect(text.toLowerCase()).toContain('actionable');
    await unmount();
  });

  it('shows empty states when there are no markets or opportunities', async () => {
    vi.stubGlobal('fetch', makeFetch({ markets: { markets: [] }, arb: { opportunities: [] } }));
    const { container, unmount } = await mount();
    const text = container.textContent.toLowerCase();
    expect(text).toMatch(/no markets/);
    expect(text).toMatch(/no arbitrage|no opportunities/);
    await unmount();
  });

  it('shows an error state when the market search fails', async () => {
    vi.stubGlobal('fetch', makeFetch({ searchOk: false }));
    const { container, unmount } = await mount();
    expect(container.textContent.toLowerCase()).toMatch(/couldn.?t|failed|unavailable|error/);
    await unmount();
  });

  it('triggers a fresh scan when Rescan is clicked (POST)', async () => {
    const { container, unmount } = await mount();
    const rescan = buttonByText(container, 'Rescan');
    expect(rescan).toBeTruthy();
    await act(async () => rescan.click());
    const postCall = fetch.mock.calls.find(
      (c) =>
        String(c[0]).includes('/api/prediction-markets/arbitrage/scan') &&
        (c[1]?.method || '').toUpperCase() === 'POST',
    );
    expect(postCall).toBeTruthy();
    await unmount();
  });
});

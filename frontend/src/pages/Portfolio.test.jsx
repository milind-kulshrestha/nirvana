import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import Portfolio from './Portfolio';
import usePortfolioStore from '../stores/portfolioStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

vi.mock('../components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-testid="mock-chart">Chart {symbol}</div>,
}));

const POSITIONS = [
  {
    account_number: '1111',
    account_name: 'Individual',
    symbol: 'NVDA',
    description: 'NVIDIA Corp',
    position_type: 'Equity',
    quantity: 100,
    broker_price: 120,
    current_value: 12000,
    cost_basis_total: 8000,
    avg_cost_basis: 80,
    today_gain_loss_dollar: 300,
    today_gain_loss_pct: 2.5,
    total_gain_loss_dollar: 4000,
    total_gain_loss_pct: 50,
    percent_of_account: 60,
  },
  {
    account_number: '1111',
    account_name: 'Individual',
    symbol: 'AAPL',
    description: 'Apple Inc',
    position_type: 'Equity',
    quantity: 40,
    broker_price: 200,
    current_value: 8000,
    cost_basis_total: 7000,
    avg_cost_basis: 175,
    today_gain_loss_dollar: -80,
    today_gain_loss_pct: -1.0,
    total_gain_loss_dollar: 1000,
    total_gain_loss_pct: 14.28,
    percent_of_account: 40,
  },
];

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <Portfolio />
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

describe('Portfolio Command Deck', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn((url) => {
        const u = String(url);
        if (u.includes('include=ohlcv')) {
          return Promise.resolve({ ok: true, json: async () => ({ ohlcv: [] }) });
        }
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }),
    );

    usePortfolioStore.setState({
      positions: POSITIONS,
      accounts: [{ number: '1111', name: 'Individual', type: 'Individual' }],
      liveQuotes: {
        NVDA: { price: 125, change: 3, changePercent: 0.0246 },
        AAPL: { price: 198, change: -2, changePercent: -0.01 },
      },
      quotesLoading: false,
      lastImport: '2026-12-20T12:00:00Z',
      activeAccount: 'all',
      status: 'idle',
      fetchPositions: vi.fn(),
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders KPI strip, allocation ribbon, holdings tape, and auto-selected position inspector', async () => {
    const { container, unmount } = await mount();
    expect(container.querySelector('[data-testid="allocation-ribbon"]')).toBeTruthy();
    expect(container.querySelector('[data-testid="holdings-tape"]')).toBeTruthy();
    const inspector = container.querySelector('[data-testid="position-inspector"]');
    expect(inspector).toBeTruthy();
    // Top holding by value is NVDA
    expect(inspector.textContent).toContain('NVDA');
    expect(inspector.textContent).toContain('NVIDIA Corp');
    await unmount();
  });

  it('switches the inspected holding when clicking another row or pressing ArrowDown', async () => {
    const { container, unmount } = await mount();
    const aaplRow = container.querySelector('[data-testid="holding-row-AAPL"]');
    expect(aaplRow).toBeTruthy();
    await act(async () => {
      aaplRow.click();
    });
    expect(container.querySelector('[data-testid="position-inspector"]').textContent).toContain('Apple Inc');

    // ArrowDown wraps back to NVDA
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown' }));
    });
    expect(container.querySelector('[data-testid="position-inspector"]').textContent).toContain('NVIDIA Corp');
    await unmount();
  });

  it('toggles between Deck split-pane and full Table ledger mode', async () => {
    const { container, unmount } = await mount();
    const tableBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Table',
    );
    expect(tableBtn).toBeTruthy();
    await act(async () => {
      tableBtn.click();
    });
    expect(container.querySelector('[data-testid="holdings-table"]')).toBeTruthy();
    expect(container.querySelector('[data-testid="position-inspector"]')).toBeFalsy();
    await unmount();
  });
});

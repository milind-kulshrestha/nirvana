import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';

import EarningsThisWeekWidget from './EarningsThisWeekWidget';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(props) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<EarningsThisWeekWidget {...props} />);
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

const earn = (over) => ({
  type: 'earnings',
  title: 'X Q3',
  date: '2026-06-25',
  time: 'AMC',
  ticker: 'AAPL',
  ...over,
});

describe('EarningsThisWeekWidget', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-06-22T12:00:00Z')); // Mon Jun 22 2026
  });
  afterEach(() => vi.useRealTimers());

  it('lists watchlist tickers reporting in the next 7 days with date + session', async () => {
    const events = [
      earn({ ticker: 'AAPL', date: '2026-06-24', time: 'AMC' }),
      earn({ ticker: 'TSLA', date: '2026-06-25', time: 'BMO' }), // not in watchlist
      earn({ ticker: 'NVDA', date: '2026-09-01' }), // outside 7-day window
    ];
    const { container, unmount } = await mount({ events, tickers: ['AAPL', 'NVDA'] });
    const html = container.innerHTML;
    expect(html).toContain('AAPL');
    expect(html).toContain('AMC');
    expect(html).toContain('Jun 24');
    expect(html).not.toContain('TSLA'); // not a watchlist ticker
    await unmount();
  });

  it('shows an empty state when no watchlist tickers report this week', async () => {
    const { container, unmount } = await mount({ events: [], tickers: ['AAPL'] });
    expect(container.innerHTML.toLowerCase()).toContain('no');
    await unmount();
  });
});

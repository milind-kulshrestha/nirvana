import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';

import Earnings from './Earnings';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const HISTORICAL = {
  quarterly: [{ period: 'Q1', fiscal_year: 2026, eps_diluted: 1.2, date: '2026-03-31' }],
  forward: [],
};

function stubFetch(events) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve({ ok: true, json: async () => ({ events, meta: {} }) })),
  );
}

async function mount(props) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<Earnings {...props} />);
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

describe('Earnings next-earnings header', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-06-22T12:00:00Z')); // Mon Jun 22 2026
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('renders the next report date, session, and countdown when available', async () => {
    stubFetch([
      { type: 'earnings', date: '2026-06-25', time: 'AMC', ticker: 'AAPL' },
    ]);
    const { container, unmount } = await mount({ symbol: 'AAPL', data: HISTORICAL });
    const html = container.innerHTML;
    expect(html).toContain('Next report');
    expect(html).toContain('Jun 25');
    expect(html).toContain('AMC');
    expect(html).toContain('in 3 days');
    expect(fetch).toHaveBeenCalled();
    expect(String(fetch.mock.calls[0][0])).toContain(
      '/api/calendar/events?type=earnings&ticker=AAPL',
    );
    await unmount();
  });

  it('hides the next-report header gracefully when none is available', async () => {
    stubFetch([]); // no upcoming earnings for this ticker
    const { container, unmount } = await mount({ symbol: 'AAPL', data: HISTORICAL });
    expect(container.innerHTML).not.toContain('Next report');
    // historical chart still renders
    expect(container.innerHTML).toContain('Quarterly EPS');
    await unmount();
  });
});

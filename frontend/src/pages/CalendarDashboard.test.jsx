import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import CalendarDashboard from './CalendarDashboard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const PAYLOAD = {
  events: [
    { id: 1, type: 'earnings', title: 'NVDA Earnings', date: '2026-06-15', time: 'AMC', ticker: 'NVDA', importance: 'medium', source: 'nasdaq', meta: null },
    { id: 2, type: 'dividend', title: 'AAPL Dividend', date: '2026-06-18', time: null, ticker: 'AAPL', importance: 'low', source: 'nasdaq', meta: null },
    { id: 3, type: 'macro', title: 'CPI Release', date: '2026-06-10', time: '08:30', ticker: null, importance: 'high', source: 'fred', meta: null },
  ],
  meta: { last_refreshed: '2026-06-09T12:00:00Z' },
};

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <CalendarDashboard />
      </MemoryRouter>,
    );
  });
  return {
    container,
    unmount: () => act(async () => {
      root.unmount();
      container.remove();
    }),
  };
}

function buttonByText(container, text) {
  return [...container.querySelectorAll('button')].find(
    (b) => b.textContent.trim() === text,
  );
}

describe('CalendarDashboard', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 5, 12)); // June 12 2026 — events fall in view
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve({ ok: true, json: async () => PAYLOAD })),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('fetches the calendar events endpoint on mount', async () => {
    const { unmount } = await mount();
    expect(fetch).toHaveBeenCalled();
    const url = String(fetch.mock.calls[0][0]);
    expect(url).toContain('/api/calendar/events');
    await unmount();
  });

  it('renders event pills from the mocked payload', async () => {
    const { container, unmount } = await mount();
    const html = container.innerHTML;
    expect(html).toContain('NVDA'); // earnings pill
    expect(html).toContain('AAPL'); // dividend pill
    expect(html).toContain('CPI Release'); // macro pill (no ticker → title)
    await unmount();
  });

  it('hides a type when its filter toggle is switched off', async () => {
    const { container, unmount } = await mount();
    expect(container.innerHTML).toContain('NVDA');

    const earningsToggle = buttonByText(container, 'Earnings');
    expect(earningsToggle).toBeTruthy();
    await act(async () => earningsToggle.click());

    expect(container.innerHTML).not.toContain('NVDA'); // earnings filtered out
    expect(container.innerHTML).toContain('AAPL'); // dividend still shown
    await unmount();
  });

  it('filters by ticker search', async () => {
    const { container, unmount } = await mount();
    const search = container.querySelector('input[type="search"], input[placeholder*="icker" i]');
    expect(search).toBeTruthy();
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(search, 'AAPL');
      search.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(container.innerHTML).toContain('AAPL');
    expect(container.innerHTML).not.toContain('NVDA');
    await unmount();
  });

  it('shows a relative staleness label and flags data older than the daily window', async () => {
    // PAYLOAD.meta.last_refreshed is 2026-06-09; system time is 2026-06-12 → 3d stale.
    const { container, unmount } = await mount();
    expect(container.innerHTML).toContain('ago'); // relative, not an absolute timestamp
    expect(container.innerHTML).toContain('text-warning'); // stale visual cue
    await unmount();
  });

  it('flags a never-loaded calendar distinctly from an event-free range', async () => {
    // Empty events AND no last_refreshed marker → the cache has never
    // successfully loaded, which must NOT read as "no events in this range".
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          json: async () => ({ events: [], meta: { last_refreshed: null } }),
        }),
      ),
    );
    const { container, unmount } = await mount();
    expect(container.textContent).toMatch(/hasn.t loaded|never/i);
    await unmount();
  });

  it('does not show the never-loaded notice once a refresh marker exists', async () => {
    // Empty range but the cache HAS loaded (marker present) → genuinely no
    // events in this window, not a never-loaded state.
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          json: async () => ({
            events: [],
            meta: { last_refreshed: '2026-06-12T08:00:00Z' },
          }),
        }),
      ),
    );
    const { container, unmount } = await mount();
    expect(container.textContent).not.toMatch(/hasn.t loaded|never loaded/i);
    await unmount();
  });
});

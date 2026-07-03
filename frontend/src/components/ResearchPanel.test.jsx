import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
// ResearchPanel only needs the event-name constant from chatStore; mock it so
// the test doesn't eval the full zustand store (which touches localStorage).
vi.mock('../stores/chatStore', () => ({
  STATE_CHANGED_EVENT: 'nirvana:state-changed',
}));

import ResearchPanel from './ResearchPanel';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const DOC = {
  slug: 'aapl',
  symbol: 'AAPL',
  name: 'Apple Inc.',
  conviction: 'high',
  last_updated: '2026-06-11',
  tags: ['mega-cap'],
  metrics: [
    { label: 'Gross Margin', value: '46.6%', trend: 'up' },
    {
      label: 'P/E',
      binding: { source: 'fundamentals', symbol: 'AAPL', field: 'pe_ratio' },
    },
  ],
  body: '## Investment Thesis\n\nServices flywheel.',
};

function jsonResponse(body, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

async function mount(symbol) {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(React.createElement(ResearchPanel, { symbol }));
  });
  return { container, unmount: () => act(async () => root.unmount()) };
}

describe('ResearchPanel', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders badge, tags, metrics, and thesis body for a loaded doc', async () => {
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(
          jsonResponse({ results: [{ data: 31.2, meta: { field: 'pe_ratio' } }] }),
        );
      }
      return Promise.resolve(jsonResponse(DOC));
    });

    // Distinct symbol per test — the module-level doc cache is keyed on it.
    const { container, unmount } = await mount('AAPL');
    const html = container.innerHTML;
    expect(html).toContain('Apple Inc.');
    expect(html).toContain('high conviction');
    expect(html).toContain('mega-cap');
    expect(html).toContain('Gross Margin');
    expect(html).toContain('46.6%');
    expect(html).toContain('31.2'); // resolved binding value
    expect(html).toContain('Services flywheel');
    await unmount();
  });

  it('renders attached artifacts so a pinned chart survives reload (issue #92)', async () => {
    const withArt = {
      ...DOC,
      slug: 'nvda',
      symbol: 'NVDA',
      name: 'Nvidia',
      metrics: [],
      artifacts: [
        {
          name: 'momentum.png',
          render_hint: 'image',
          url: '/api/artifacts/research/nvda/momentum.png',
        },
      ],
    };
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      return Promise.resolve(jsonResponse(withArt));
    });

    const { container, unmount } = await mount('NVDA');
    const html = container.innerHTML;
    expect(html).toContain('<img');
    expect(html).toContain('/api/artifacts/research/nvda/momentum.png');
    expect(html).toContain('momentum.png');
    await unmount();
  });

  it('shows the empty-state prompt on 404', async () => {
    fetch.mockResolvedValue(jsonResponse({ detail: 'not found' }, 404));

    const { container, unmount } = await mount('ZZZZ');
    expect(container.innerHTML).toContain(
      'No research yet — ask the agent to research ZZZZ.',
    );
    await unmount();
  });

  it('refetches and re-renders after a research state-change event (GH #24)', async () => {
    const v1 = {
      ...DOC,
      slug: 'tsla',
      symbol: 'TSLA',
      name: 'Tesla v1',
      metrics: [],
      body: 'thesis one',
    };
    const v2 = { ...v1, name: 'Tesla v2', body: 'thesis two' };
    let current = v1;
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      return Promise.resolve(jsonResponse(current));
    });

    const { container, unmount } = await mount('TSLA');
    expect(container.innerHTML).toContain('Tesla v1');

    // Agent rewrites TSLA research via a confirmed action → bus event.
    current = v2;
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(STATE_CHANGED_EVENT, { detail: { resources: ['research'] } }),
      );
    });

    expect(container.innerHTML).toContain('Tesla v2');
    expect(container.innerHTML).not.toContain('Tesla v1');
    await unmount();
  });

  it('serves a cached doc without refetching', async () => {
    fetch.mockResolvedValue(jsonResponse(DOC));
    // AAPL was cached by the first test's fetch.
    const { container, unmount } = await mount('AAPL');
    expect(container.innerHTML).toContain('Apple Inc.');
    // Only the bindings resolve call, not the doc fetch.
    const docCalls = fetch.mock.calls.filter(
      ([url]) => String(url).includes('/by-symbol/'),
    );
    expect(docCalls).toHaveLength(0);
    await unmount();
  });
});

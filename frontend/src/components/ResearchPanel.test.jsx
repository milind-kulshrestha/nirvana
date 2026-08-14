import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';

// #224: ResearchPanel reads a unified note (the `views` kind). It maps the
// requested symbol to a note by scanning view summaries' subjects, then GETs
// the full note by slug and renders view.blocks. Only needs the event-name
// constant from chatStore; mock it so the test doesn't eval the full store.
vi.mock('../stores/chatStore', () => ({
  STATE_CHANGED_EVENT: 'nirvana:state-changed',
}));

// Drive the views summary list through a hoisted, mutable holder.
const store = vi.hoisted(() => ({ views: [] }));
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      views: store.views,
      loadKind: () => {},
    }),
}));

import ResearchPanel from './ResearchPanel';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// A unified note (views/{slug}.json → to_dict()): blocks carry markdown +
// metric_grid; artifacts is a top-level list.
const NOTE = {
  slug: 'aapl',
  title: 'Apple Inc.',
  name: 'Apple Inc.',
  subjects: ['AAPL'],
  conviction: 'high',
  tags: ['mega-cap'],
  blocks: [
    {
      kind: 'metric_grid',
      items: [
        { label: 'Gross Margin', value: '46.6%', trend: 'up' },
        {
          label: 'P/E',
          binding: { source: 'fundamentals', symbol: 'AAPL', field: 'pe_ratio' },
        },
      ],
    },
    { kind: 'markdown', content: '## Investment Thesis\n\nServices flywheel.' },
  ],
  artifacts: [],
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

describe('ResearchPanel (unified notes)', () => {
  beforeEach(() => {
    store.views = [];
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders badge, tags, metrics, and thesis body from view.blocks', async () => {
    store.views = [{ slug: 'aapl', name: 'Apple Inc.', subjects: ['AAPL'] }];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(
          jsonResponse({ results: [{ data: 31.2, meta: { field: 'pe_ratio' } }] }),
        );
      }
      return Promise.resolve(jsonResponse(NOTE));
    });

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

  it('fetches the note by its slug from the views kind (not by-symbol)', async () => {
    store.views = [{ slug: 'brk-b', name: 'Berkshire', subjects: ['BRK.B'] }];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      return Promise.resolve(
        jsonResponse({
          slug: 'brk-b',
          subjects: ['BRK.B'],
          blocks: [{ kind: 'markdown', content: 'Float compounder.' }],
        }),
      );
    });

    const { container, unmount } = await mount('BRK.B');
    expect(container.innerHTML).toContain('Float compounder');
    const noteCalls = fetch.mock.calls.map(([url]) => String(url));
    // Resolved by slug against the views kind; the retired by-symbol path is gone.
    expect(noteCalls.some((u) => u.includes('/api/files/views/brk-b'))).toBe(true);
    expect(noteCalls.some((u) => u.includes('/by-symbol/'))).toBe(false);
    await unmount();
  });

  it('renders top-level artifacts so a pinned chart survives reload (issue #92)', async () => {
    store.views = [{ slug: 'nvda', name: 'Nvidia', subjects: ['NVDA'] }];
    const withArt = {
      slug: 'nvda',
      name: 'Nvidia',
      subjects: ['NVDA'],
      blocks: [{ kind: 'markdown', content: 'thesis' }],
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

  it('shows the empty-state prompt when the symbol has no note', async () => {
    // No matching subject in the views list → genuinely absent (no fetch needed).
    store.views = [{ slug: 'aapl', name: 'Apple', subjects: ['AAPL'] }];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      return Promise.resolve(jsonResponse({ detail: 'not found' }, 404));
    });

    const { container, unmount } = await mount('ZZZZ');
    expect(container.innerHTML).toContain(
      'No research yet — ask the agent to research ZZZZ.',
    );
    await unmount();
  });

  it('refetches and re-renders after a VIEWS state-change event (GH #24)', async () => {
    store.views = [{ slug: 'tsla', name: 'Tesla', subjects: ['TSLA'] }];
    const v1 = {
      slug: 'tsla',
      name: 'Tesla v1',
      subjects: ['TSLA'],
      blocks: [{ kind: 'markdown', content: 'thesis one' }],
    };
    const v2 = { ...v1, name: 'Tesla v2', blocks: [{ kind: 'markdown', content: 'thesis two' }] };
    let current = v1;
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      return Promise.resolve(jsonResponse(current));
    });

    const { container, unmount } = await mount('TSLA');
    expect(container.innerHTML).toContain('Tesla v1');

    // Agent rewrites the note via a confirmed action → bus event on `views`.
    current = v2;
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(STATE_CHANGED_EVENT, { detail: { resources: ['views'] } }),
      );
    });

    expect(container.innerHTML).toContain('Tesla v2');
    expect(container.innerHTML).not.toContain('Tesla v1');
    await unmount();
  });

  it('ignores a state-change event that does not touch views', async () => {
    store.views = [{ slug: 'meta', name: 'Meta v1', subjects: ['META'] }];
    const v1 = {
      slug: 'meta',
      name: 'Meta v1',
      subjects: ['META'],
      blocks: [{ kind: 'markdown', content: 'one' }],
    };
    let current = v1;
    let noteFetches = 0;
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve(jsonResponse({ results: [] }));
      }
      noteFetches += 1;
      return Promise.resolve(jsonResponse(current));
    });

    const { container, unmount } = await mount('META');
    expect(container.innerHTML).toContain('Meta v1');
    const before = noteFetches;

    // An unrelated resource changed (e.g. watchlist) — must NOT evict/refetch.
    current = { ...v1, name: 'Meta v2' };
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(STATE_CHANGED_EVENT, {
          detail: { resources: ['watchlist'] },
        }),
      );
    });
    expect(noteFetches).toBe(before);
    expect(container.innerHTML).toContain('Meta v1');
    await unmount();
  });
});

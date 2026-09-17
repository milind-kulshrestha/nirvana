import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

// CandlestickChart pulls heavy deps via the block renderer chain; stub it.
vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

// Drive the views list through a hoisted, mutable holder so each test can set
// what the tab strip sees before mounting.
const store = vi.hoisted(() => ({ views: [] }));
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      views: store.views,
      loadKind: () => {},
      deleteFile: () => Promise.resolve(),
    }),
}));

import ViewsLayout, { ViewsIndex } from './ViewsLayout';
import ViewPage from './ViewPage';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(initialPath) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="views" element={<ViewsLayout />}>
            <Route index element={<ViewsIndex />} />
            <Route path=":slug" element={<ViewPage />} />
          </Route>
        </Routes>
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

describe('ViewsLayout', () => {
  beforeEach(() => {
    store.views = [];
    vi.stubGlobal('fetch', vi.fn());
    fetch.mockImplementation((url) => {
      const u = String(url);
      const m = u.match(/\/api\/files\/views\/(\w+)/);
      if (m) {
        const slug = m[1];
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            slug,
            title: `${slug} dashboard`,
            blocks: [{ kind: 'markdown', content: `# ${slug}` }],
            schema_version: 1,
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders one tab per saved view, each linking to /views/<slug>', async () => {
    store.views = [
      { slug: 'alpha', name: 'Alpha' },
      { slug: 'beta', name: 'Beta' },
    ];
    const { container, unmount } = await mount('/views/alpha');
    const tabs = [...container.querySelectorAll('[role="tab"]')];
    expect(tabs.map((t) => t.textContent.trim())).toEqual(['Alpha', 'Beta']);
    expect(tabs.map((t) => t.getAttribute('href'))).toEqual([
      '/views/alpha',
      '/views/beta',
    ]);
    await unmount();
  });

  it('shows a friendly empty state and no tabs when there are no views', async () => {
    store.views = [];
    const { container, unmount } = await mount('/views');
    expect(container.querySelectorAll('[role="tab"]')).toHaveLength(0);
    expect(container.textContent).toMatch(/no views/i);
    await unmount();
  });

  it('selects the first view at the /views index', async () => {
    store.views = [
      { slug: 'alpha', name: 'Alpha' },
      { slug: 'beta', name: 'Beta' },
    ];
    const { container, unmount } = await mount('/views');
    // Index redirects to the first view, whose dashboard renders.
    expect(container.textContent).toContain('alpha dashboard');
    const active = container.querySelector('[role="tab"][aria-current="page"]');
    expect(active.textContent.trim()).toBe('Alpha');
    await unmount();
  });

  it('renders the selected view when a tab is clicked', async () => {
    store.views = [
      { slug: 'alpha', name: 'Alpha' },
      { slug: 'beta', name: 'Beta' },
    ];
    const { container, unmount } = await mount('/views/alpha');
    expect(container.textContent).toContain('alpha dashboard');

    const betaTab = [...container.querySelectorAll('[role="tab"]')].find(
      (t) => t.textContent.trim() === 'Beta',
    );
    await act(async () => {
      betaTab.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(container.textContent).toContain('beta dashboard');
    const active = container.querySelector('[role="tab"][aria-current="page"]');
    expect(active.textContent.trim()).toBe('Beta');
    await unmount();
  });

  it('marks the deep-linked view tab active', async () => {
    store.views = [
      { slug: 'alpha', name: 'Alpha' },
      { slug: 'beta', name: 'Beta' },
    ];
    const { container, unmount } = await mount('/views/beta');
    const active = container.querySelector('[role="tab"][aria-current="page"]');
    expect(active.textContent.trim()).toBe('Beta');
    expect(container.textContent).toContain('beta dashboard');
    await unmount();
  });
});

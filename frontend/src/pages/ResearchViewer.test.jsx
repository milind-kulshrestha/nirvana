import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

// ResearchPanel only needs the event-name constant from chatStore; mock it so
// the test doesn't eval the full zustand store (which touches localStorage).
vi.mock('../stores/chatStore', () => ({
  STATE_CHANGED_EVENT: 'nirvana:state-changed',
}));

// Resolve slug -> symbol from the research store list.
const store = vi.hoisted(() => ({ research: [] }));
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      research: store.research,
      loadKind: () => {},
    }),
}));

import ResearchViewer from './ResearchViewer';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(slug) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[`/research/${slug}`]}>
        <Routes>
          <Route path="research/:slug" element={<ResearchViewer />} />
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

describe('ResearchViewer', () => {
  beforeEach(() => {
    store.research = [
      { slug: 'aapl', symbol: 'AAPL', name: 'Apple thesis', conviction: 'high' },
    ];
    vi.stubGlobal('fetch', vi.fn());
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/files/research/by-symbol/AAPL')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            slug: 'aapl',
            symbol: 'AAPL',
            name: 'Apple thesis',
            conviction: 'high',
            tags: [],
            metrics: [],
            body: '## Thesis\n\nStrong moat and pricing power.',
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders the doc read-only (reusing ResearchPanel) with an Edit affordance to the JSON editor', async () => {
    const { container, unmount } = await mount('aapl');
    // ResearchPanel rendering is reused — its markdown body shows.
    expect(container.textContent).toContain('Strong moat');
    expect(container.textContent).toContain('Apple thesis');

    // Edit affordance routes to the raw JSON editor.
    const editLink = [...container.querySelectorAll('a')].find(
      (a) => a.getAttribute('href') === '/files/research/aapl',
    );
    expect(editLink).toBeTruthy();
    expect(editLink.textContent.toLowerCase()).toContain('edit');
    await unmount();
  });
});

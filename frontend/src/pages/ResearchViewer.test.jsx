import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

// #224: the viewer reads a unified note (the `views` kind). It only needs the
// event-name constant from chatStore; mock it so we don't eval the full store.
vi.mock('../stores/chatStore', () => ({
  STATE_CHANGED_EVENT: 'nirvana:state-changed',
}));

// The viewer resolves the note's symbol from the views summary list (subjects),
// never by inverting the slug. It also reads the research list to decide the
// Edit target for a not-yet-migrated legacy note.
const store = vi.hoisted(() => ({ views: [], research: [] }));
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      views: store.views,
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

describe('ResearchViewer (unified notes)', () => {
  beforeEach(() => {
    store.views = [];
    store.research = [];
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders a unified note read-only (blocks) with an Edit link to the views editor', async () => {
    store.views = [
      { slug: 'aapl', name: 'Apple thesis', subjects: ['AAPL'], conviction: 'high' },
    ];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/files/views/aapl')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            slug: 'aapl',
            name: 'Apple thesis',
            title: 'Apple thesis',
            subjects: ['AAPL'],
            conviction: 'high',
            tags: [],
            blocks: [
              {
                kind: 'markdown',
                content: '## Thesis\n\nStrong moat and pricing power.',
              },
            ],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
    });

    const { container, unmount } = await mount('aapl');
    expect(container.textContent).toContain('Strong moat');
    expect(container.textContent).toContain('Apple thesis');
    // Symbol comes from subjects, shown to the user.
    expect(container.textContent).toContain('AAPL');

    // Edit affordance routes to the raw JSON editor of the VIEWS kind.
    const editLink = [...container.querySelectorAll('a')].find(
      (a) => a.getAttribute('href') === '/files/views/aapl',
    );
    expect(editLink).toBeTruthy();
    expect(editLink.textContent.toLowerCase()).toContain('edit');
    // The retired research editor path must not be linked.
    const legacyEdit = [...container.querySelectorAll('a')].find(
      (a) => a.getAttribute('href') === '/files/research/aapl',
    );
    expect(legacyEdit).toBeFalsy();
    await unmount();
  });

  it('resolves a dotted-ticker note by subject, not by inverting the slug', async () => {
    // slug 'brk-b' does not invert cleanly to 'BRK.B' — must match on subjects.
    store.views = [{ slug: 'brk-b', name: 'Berkshire', subjects: ['BRK.B'] }];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/files/views/brk-b')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            slug: 'brk-b',
            name: 'Berkshire',
            subjects: ['BRK.B'],
            blocks: [{ kind: 'markdown', content: 'Float compounder.' }],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
    });
    const { container, unmount } = await mount('brk-b');
    expect(container.textContent).toContain('Float compounder');
    expect(container.textContent).toContain('BRK.B');
    await unmount();
  });

  it('shows a spinner while the summary list is still empty (loading)', async () => {
    store.views = [];
    fetch.mockImplementation(() =>
      Promise.resolve({ ok: true, status: 200, json: async () => ({}) }),
    );
    const { container, unmount } = await mount('aapl');
    // Loading state: a spinner, not the "absent" message.
    expect(container.querySelector('.animate-spin')).toBeTruthy();
    expect(container.textContent).not.toMatch(/No research named/i);
    await unmount();
  });

  it('shows a genuinely-absent message when the slug is not among loaded notes', async () => {
    store.views = [{ slug: 'nvda', name: 'Nvidia', subjects: ['NVDA'] }];
    fetch.mockImplementation(() =>
      Promise.resolve({ ok: true, status: 200, json: async () => ({}) }),
    );
    const { container, unmount } = await mount('aapl');
    expect(container.textContent).toMatch(/No research named/i);
    expect(container.querySelector('.animate-spin')).toBeFalsy();
    await unmount();
  });

  it('points Edit at the research editor for a not-yet-migrated legacy note', async () => {
    // The note appears in `views` (dual-read of the legacy .md) but is still on
    // disk as research/<slug>.md — so it must edit there, not via the views
    // editor (which would 404 with no .json yet).
    store.views = [{ slug: 'aapl', name: 'Apple thesis', subjects: ['AAPL'] }];
    store.research = [{ slug: 'aapl', symbol: 'AAPL', name: 'Apple thesis' }];
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/files/views/aapl')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            slug: 'aapl',
            subjects: ['AAPL'],
            blocks: [{ kind: 'markdown', content: 'legacy thesis' }],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
    });
    const { container, unmount } = await mount('aapl');
    const editHrefs = [...container.querySelectorAll('a')].map((a) =>
      a.getAttribute('href'),
    );
    expect(editHrefs).toContain('/files/research/aapl');
    expect(editHrefs).not.toContain('/files/views/aapl');
    await unmount();
  });
});

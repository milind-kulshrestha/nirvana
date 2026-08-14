import { describe, it, expect, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

// #224: research folds into unified notes ("views"). The index reads the
// `views` kind and filters to *symbol notes* — a view whose subjects carry a
// ticker-shaped string. Drive the views list through a hoisted, mutable holder.
const store = vi.hoisted(() => ({ views: [] }));
const loadKind = vi.hoisted(() => vi.fn());
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      views: store.views,
      loadKind,
    }),
}));

import ResearchIndex from './ResearchIndex';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/research']}>
        <ResearchIndex />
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

describe('ResearchIndex (unified notes)', () => {
  it('loads the views kind, not the retired research kind', async () => {
    store.views = [];
    loadKind.mockClear();
    const { unmount } = await mount();
    expect(loadKind).toHaveBeenCalledWith('views');
    expect(loadKind).not.toHaveBeenCalledWith('research');
    await unmount();
  });

  it('lists symbol notes (ticker subject + conviction) linking to /research/<slug>', async () => {
    store.views = [
      {
        slug: 'aapl',
        name: 'Apple thesis',
        subjects: ['AAPL'],
        conviction: 'high',
      },
      { slug: 'nvda', name: 'Nvidia', subjects: ['NVDA'], conviction: 'medium' },
    ];
    const { container, unmount } = await mount();

    const links = [...container.querySelectorAll('a')].filter((a) =>
      a.getAttribute('href')?.startsWith('/research/'),
    );
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/research/aapl',
      '/research/nvda',
    ]);
    expect(container.textContent).toContain('AAPL');
    expect(container.textContent).toContain('Apple thesis');
    expect(container.textContent.toLowerCase()).toContain('high');
    await unmount();
  });

  it('accepts dotted tickers (BRK.B) and excludes theme-only notes', async () => {
    store.views = [
      { slug: 'brk-b', name: 'Berkshire', subjects: ['BRK.B'] },
      {
        slug: 'ai-datacenter-capex',
        name: 'AI Datacenter Capex',
        subjects: ['AI infra', 'capex'],
      },
    ];
    const { container, unmount } = await mount();

    const hrefs = [...container.querySelectorAll('a')]
      .map((a) => a.getAttribute('href'))
      .filter((h) => h?.startsWith('/research/'));
    // BRK.B note kept; the theme-only note filtered out.
    expect(hrefs).toEqual(['/research/brk-b']);
    expect(container.textContent).toContain('BRK.B');
    expect(container.textContent).not.toContain('AI Datacenter Capex');
    await unmount();
  });

  it('keeps a promoted symbol note (workflow attached) in the list', async () => {
    // Promotion = attaching a workflow; it must NOT vanish from /research.
    store.views = [
      {
        slug: 'tsla',
        name: 'Tesla',
        subjects: ['TSLA'],
        workflow: { schedule: { type: 'recurring', frequency: 'daily' } },
      },
    ];
    const { container, unmount } = await mount();
    const hrefs = [...container.querySelectorAll('a')]
      .map((a) => a.getAttribute('href'))
      .filter((h) => h?.startsWith('/research/'));
    expect(hrefs).toEqual(['/research/tsla']);
    await unmount();
  });

  it('preserves list_views ordering (no new sort)', async () => {
    store.views = [
      { slug: 'zzz', name: 'Zeta', subjects: ['ZZZ'] },
      { slug: 'aaa', name: 'Alpha', subjects: ['AAA'] },
    ];
    const { container, unmount } = await mount();
    const hrefs = [...container.querySelectorAll('a')]
      .map((a) => a.getAttribute('href'))
      .filter((h) => h?.startsWith('/research/'));
    expect(hrefs).toEqual(['/research/zzz', '/research/aaa']);
    await unmount();
  });

  it('shows a friendly empty state when there are no symbol notes', async () => {
    // Theme-only notes present, but no symbol note → the same empty state.
    store.views = [
      { slug: 'macro', name: 'Macro', subjects: ['rates'] },
    ];
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')].filter((a) =>
      a.getAttribute('href')?.startsWith('/research/'),
    );
    expect(links).toHaveLength(0);
    expect(container.textContent.toLowerCase()).toMatch(/no research/);
    await unmount();
  });
});

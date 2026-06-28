import { describe, it, expect, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

// Drive the research list through a hoisted, mutable holder.
const store = vi.hoisted(() => ({ research: [] }));
vi.mock('../stores/filesStore', () => ({
  default: (selector) =>
    selector({
      research: store.research,
      loadKind: () => {},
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

describe('ResearchIndex', () => {
  it('lists each research doc (symbol + conviction) linking to /research/<slug>', async () => {
    store.research = [
      { slug: 'aapl', symbol: 'AAPL', name: 'Apple thesis', conviction: 'high' },
      { slug: 'nvda', symbol: 'NVDA', name: 'Nvidia', conviction: 'medium' },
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

  it('shows a friendly empty state and no rows when there are no docs', async () => {
    store.research = [];
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')].filter((a) =>
      a.getAttribute('href')?.startsWith('/research/'),
    );
    expect(links).toHaveLength(0);
    expect(container.textContent.toLowerCase()).toMatch(/no research/);
    await unmount();
  });
});

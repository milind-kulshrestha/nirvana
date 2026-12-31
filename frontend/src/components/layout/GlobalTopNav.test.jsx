import { describe, it, expect } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import GlobalTopNav from './GlobalTopNav';
import useLayoutStore from '../../stores/layoutStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(initialPath = '/') {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[initialPath]}>
        <GlobalTopNav />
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

describe('GlobalTopNav (4-pillar consolidation)', () => {
  it('exposes the 4 core pillars: Desk, Investments, Operations, Markets', async () => {
    const { container, unmount } = await mount('/');
    const links = [...container.querySelectorAll('a')];
    const labels = links.map((a) => a.textContent.trim());
    expect(labels).toEqual(['Desk', 'Investments', 'Operations', 'Markets']);
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/',
      '/watchlists',
      '/views',
      '/radar',
    ]);
    await unmount();
  });

  it('shows the persistent Ask AI drawer button on non-Desk routes', async () => {
    const onDesk = await mount('/');
    expect(onDesk.container.textContent).not.toContain('Ask AI');
    await onDesk.unmount();

    const onPortfolio = await mount('/portfolio');
    expect(onPortfolio.container.textContent).toContain('Ask AI');
    await onPortfolio.unmount();
  });

  it('switches deskView back to desk when clicking Desk from an active thread', async () => {
    useLayoutStore.setState({ deskView: 'thread' });
    const { container, unmount } = await mount('/');
    const deskLink = [...container.querySelectorAll('a')].find((a) =>
      a.textContent.includes('Desk'),
    );
    await act(async () => {
      deskLink.click();
    });
    expect(useLayoutStore.getState().deskView).toBe('desk');
    await unmount();
  });
});

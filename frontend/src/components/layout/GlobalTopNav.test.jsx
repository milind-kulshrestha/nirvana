import { describe, it, expect } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import GlobalTopNav from './GlobalTopNav';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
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

describe('GlobalTopNav', () => {
  it('exposes a single Views entry that navigates to /views', async () => {
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')];
    const viewsLinks = links.filter((a) => a.textContent.includes('Views'));
    expect(viewsLinks).toHaveLength(1);
    expect(viewsLinks[0].getAttribute('href')).toBe('/views');
    await unmount();
  });

  it('exposes a single Alerts entry that navigates to /alerts', async () => {
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')];
    const alertsLinks = links.filter((a) => a.textContent.includes('Alerts'));
    expect(alertsLinks).toHaveLength(1);
    expect(alertsLinks[0].getAttribute('href')).toBe('/alerts');
    await unmount();
  });

  it('exposes a single Radar entry that navigates to /radar', async () => {
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')];
    const radarLinks = links.filter((a) => a.textContent.includes('Radar'));
    expect(radarLinks).toHaveLength(1);
    expect(radarLinks[0].getAttribute('href')).toBe('/radar');
    await unmount();
  });

  it('exposes a single Research entry that navigates to /research', async () => {
    const { container, unmount } = await mount();
    const links = [...container.querySelectorAll('a')];
    const researchLinks = links.filter((a) =>
      a.textContent.includes('Research'),
    );
    expect(researchLinks).toHaveLength(1);
    expect(researchLinks[0].getAttribute('href')).toBe('/research');
    await unmount();
  });
});

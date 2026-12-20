import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import PillarSubNav from './PillarSubNav';
import useInboxStore from '../../stores/inboxStore';
import GlobalTopNav from './GlobalTopNav';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(element, initialPath = '/') {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[initialPath]}>{element}</MemoryRouter>,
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

describe('Companion UX consolidation', () => {
  beforeEach(() => {
    useInboxStore.setState({ pulse: null, loading: false, error: null });
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('PillarSubNav renders Investments sub-links on /watchlists and hides on Desk /', async () => {
    const onDesk = await mount(<PillarSubNav />, '/');
    expect(onDesk.container.textContent).toBe('');
    await onDesk.unmount();

    const onWatchlists = await mount(<PillarSubNav />, '/watchlists');
    expect(onWatchlists.container.textContent).toContain('Watchlists');
    expect(onWatchlists.container.textContent).toContain('Portfolio');
    await onWatchlists.unmount();

    const onOps = await mount(<PillarSubNav />, '/alerts');
    expect(onOps.container.textContent).toContain('Reports');
    expect(onOps.container.textContent).toContain('Research');
    expect(onOps.container.textContent).toContain('Alerts');
    expect(onOps.container.textContent).toContain('Schedules');
    await onOps.unmount();
  });

  it('GlobalTopNav shows the live attention badge on Desk when inbox items or pending actions exist', async () => {
    useInboxStore.setState({
      pulse: { unread_count: 2, pending_actions_count: 1, inbox: [] },
    });
    const { container, unmount } = await mount(<GlobalTopNav />, '/portfolio');
    const badge = container.querySelector('[data-testid="desk-attention-badge"]');
    expect(badge).toBeTruthy();
    expect(badge.textContent).toBe('3');
    await unmount();
  });
});

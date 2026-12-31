import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

vi.hoisted(() => {
  const lsStore = {};
  Object.defineProperty(globalThis, 'localStorage', {
    value: {
      getItem: (k) => lsStore[k] ?? null,
      setItem: (k, v) => {
        lsStore[k] = String(v);
      },
      removeItem: (k) => {
        delete lsStore[k];
      },
    },
    writable: true,
  });
});

import TopBar from './TopBar';
import useChatStore from '../../stores/chatStore';
import useLayoutStore from '../../stores/layoutStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mountTopBar(props = {}) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <TopBar {...props} />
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

describe('TopBar navigation refresh', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [],
      }),
    );
    useChatStore.setState({
      conversations: [
        { id: 1, short_name: 'C1', title: 'AAPL Deep Dive' },
        { id: 2, short_name: 'C2', title: 'Portfolio Risk' },
      ],
      currentConversationId: 1,
      messages: [{ id: 10, role: 'user', content: 'hi' }],
      isStreaming: false,
      tokenUsage: null,
      loadConversations: vi.fn(),
    });
    useLayoutStore.setState({
      deskView: 'thread',
      memoryDrawerOpen: false,
      handoffReturnPath: null,
      handoffReturnLabel: null,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('replaces [Canvas | Chat] with [Desk | Thread] and switches views cleanly', async () => {
    const onViewChange = vi.fn();
    const { container, unmount } = await mountTopBar({
      activeView: 'thread',
      onViewChange,
      hasThread: true,
    });

    const tabs = [...container.querySelectorAll('[role="tab"]')];
    expect(tabs.map((t) => t.textContent.trim())).toEqual(['Desk', 'Thread']);
    expect(container.textContent).not.toContain('Canvas');
    expect(container.textContent).not.toContain('Chat');

    await act(async () => {
      tabs[0].click();
    });
    expect(onViewChange).toHaveBeenCalledWith('desk');

    await unmount();
  });

  it('disables the Thread tab when there is no active thread', async () => {
    const onViewChange = vi.fn();
    const { container, unmount } = await mountTopBar({
      activeView: 'desk',
      onViewChange,
      hasThread: false,
    });

    const tabs = [...container.querySelectorAll('[role="tab"]')];
    expect(tabs[0].disabled).toBe(false);
    expect(tabs[1].disabled).toBe(true);

    await unmount();
  });

  it('elevates TopBar above the stream and portals conversation & context dropdowns outside .glass-bar', async () => {
    const { container, unmount } = await mountTopBar({
      activeView: 'thread',
      onViewChange: vi.fn(),
      hasThread: true,
    });

    const bar = container.firstElementChild;
    expect(bar.className).toContain('relative');
    expect(bar.className).toContain('z-20');

    // Open conversation dropdown (Radix DropdownMenuTrigger opens on pointerdown)
    const convTrigger = container.querySelector('button[aria-label="Select conversation"]');
    await act(async () => {
      convTrigger.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
      convTrigger.click();
    });

    const portaledConvMenu = [...document.body.querySelectorAll('[role="menu"]')].find((el) =>
      el.textContent.includes('AAPL Deep Dive'),
    );
    expect(portaledConvMenu).toBeTruthy();
    // Must be portaled outside TopBar's .glass-bar stacking context so Thread content cannot cover it
    expect(bar.contains(portaledConvMenu)).toBe(false);

    // Close conversation menu and open Context picker
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    });

    const ctxTrigger = container.querySelector('button[aria-label="Attach context"]');
    await act(async () => {
      ctxTrigger.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
      ctxTrigger.click();
    });

    const portaledCtxMenu = [...document.body.querySelectorAll('[role="menu"]')].find((el) =>
      el.textContent.includes('Attach Context'),
    );
    expect(portaledCtxMenu).toBeTruthy();
    expect(bar.contains(portaledCtxMenu)).toBe(false);

    await unmount();
  });
});

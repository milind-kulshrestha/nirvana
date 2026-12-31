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

vi.mock('../components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

import AgentHub from './AgentHub';
import useChatStore from '../stores/chatStore';
import useLayoutStore from '../stores/layoutStore';
import useCanvasStore from '../stores/canvasStore';
import useInboxStore from '../stores/inboxStore';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mountHub() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/']}>
        <AgentHub />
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

describe('AgentHub Desk ↔ Thread navigation', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [],
      }),
    );
    useInboxStore.setState({ pulse: null, snoozedItems: [], loading: false, error: null });
    useCanvasStore.setState({ blocks: [], activeBlockId: null });
    useChatStore.setState({
      conversations: [{ id: 1, short_name: 'C1', title: 'NVDA Thesis' }],
      currentConversationId: 1,
      messages: [
        { id: 101, role: 'user', content: 'Analyze NVDA valuation' },
        { id: 102, role: 'assistant', content: 'NVDA trades at 35x forward earnings.' },
      ],
      isStreaming: false,
      loadingMessages: false,
      pendingActions: [],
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

  it('switches from an active Thread back to Companion Desk and back to Thread without losing messages', async () => {
    const { container, unmount } = await mountHub();

    // Initially viewing Thread
    expect(container.textContent).toContain('NVDA trades at 35x forward earnings.');
    expect(container.textContent).not.toContain('Companion Desk');

    // Click Desk tab in TopBar
    const tabs = [...container.querySelectorAll('[role="tab"]')];
    const deskTab = tabs.find((t) => t.textContent.trim() === 'Desk');
    const threadTab = tabs.find((t) => t.textContent.trim() === 'Thread');
    expect(deskTab).toBeTruthy();
    expect(threadTab).toBeTruthy();

    await act(async () => {
      deskTab.click();
    });

    // Now on main Desk page while conversation stays preserved
    expect(container.textContent).toContain('Companion Desk');
    expect(useChatStore.getState().messages).toHaveLength(2);
    expect(threadTab.disabled).toBe(false);

    // Click Thread tab to return directly to the active conversation
    await act(async () => {
      threadTab.click();
    });

    expect(container.textContent).toContain('NVDA trades at 35x forward earnings.');
    expect(container.textContent).not.toContain('Companion Desk');

    await unmount();
  });
});

import { describe, it, expect, beforeEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';

// chatStore reads localStorage at module eval — stub before importing.
const store = {};
Object.defineProperty(globalThis, 'localStorage', {
  value: {
    getItem: (k) => store[k] ?? null,
    setItem: (k, v) => { store[k] = String(v); },
    removeItem: (k) => { delete store[k]; },
  },
  writable: true,
});

const { default: PendingActionsBar } = await import('./PendingActionsBar');
const { default: useChatStore } = await import('../../stores/chatStore');

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount() {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(React.createElement(PendingActionsBar));
  });
  return { container, root };
}

function clickDetails(container) {
  const btn = [...container.querySelectorAll('button')].find((b) =>
    b.textContent.includes('Details'),
  );
  return act(async () => btn.click());
}

describe('PendingActionsBar', () => {
  beforeEach(() => {
    useChatStore.setState({ pendingActions: [] });
  });

  it('renders nothing when there are no pending actions', async () => {
    const { container } = await mount();
    expect(container.innerHTML).toBe('');
  });

  it('toggles a markdown preview for workspace research saves', async () => {
    useChatStore.setState({
      pendingActions: [
        {
          id: 1,
          action_type: 'workspace',
          description: 'Agent wants to: workspace …',
          payload: {
            operation: 'save',
            template: 'research',
            symbol: 'AAPL',
            conviction: 'high',
            body: '## Thesis\n\nServices flywheel.',
          },
        },
      ],
    });

    const { container } = await mount();
    expect(container.innerHTML).not.toContain('Services flywheel');

    await clickDetails(container);
    expect(container.innerHTML).toContain('Services flywheel');
    expect(container.innerHTML).toContain('<h2'); // markdown, not raw JSON
    expect(container.innerHTML).toContain('high conviction');
  });

  it('shows pretty-printed view JSON for workspace view saves', async () => {
    useChatStore.setState({
      pendingActions: [
        {
          id: 2,
          action_type: 'workspace',
          description: 'Agent wants to: workspace …',
          payload: {
            operation: 'save',
            slug: 'semis',
            view: { schema_version: 1, title: 'Semis', blocks: [] },
          },
        },
      ],
    });

    const { container } = await mount();
    await clickDetails(container);
    expect(container.innerHTML).toContain('schema_version');
    expect(container.innerHTML).toContain('Semis');
  });

  it('omits the Details toggle when the action has no payload', async () => {
    useChatStore.setState({
      pendingActions: [
        { id: 3, action_type: 'create_monitor', description: 'watch AAPL' },
      ],
    });

    const { container } = await mount();
    expect(container.innerHTML).toContain('watch AAPL');
    expect(container.innerHTML).not.toContain('Details');
  });

  it('disables both controls and shows in-progress state while confirming (#232)', async () => {
    useChatStore.setState({
      pendingActions: [
        { id: 4, action_type: 'create_watchlist', description: 'make list' },
      ],
      actionStates: { 4: 'confirming' },
    });

    const { container } = await mount();
    const buttons = [...container.querySelectorAll('button')];
    // Every control for this card is disabled while resolution is in flight.
    expect(buttons.every((b) => b.disabled)).toBe(true);
    // A visible in-progress cue is present.
    expect(container.innerHTML).toContain('Approving');
  });

  it('disables controls while rejecting (#232)', async () => {
    useChatStore.setState({
      pendingActions: [
        { id: 5, action_type: 'create_watchlist', description: 'make list' },
      ],
      actionStates: { 5: 'rejecting' },
    });

    const { container } = await mount();
    const buttons = [...container.querySelectorAll('button')];
    expect(buttons.every((b) => b.disabled)).toBe(true);
    expect(container.innerHTML).toContain('Rejecting');
  });
});

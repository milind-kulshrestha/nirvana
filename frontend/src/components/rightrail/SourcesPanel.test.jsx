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

const { default: SourcesPanel } = await import('./SourcesPanel');
const { default: useChatStore } = await import('../../stores/chatStore');

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount() {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(React.createElement(SourcesPanel));
  });
  return container;
}

const seed = (tools) =>
  useChatStore.setState({
    messages: [{ role: 'assistant', toolCalls: tools.map((tool) => ({ tool })) }],
  });

describe('SourcesPanel TOOL_SOURCE_MAP', () => {
  beforeEach(() => useChatStore.setState({ messages: [] }));

  it('labels each composite tool with a human source name', async () => {
    seed(['stocks', 'watchlist', 'get_portfolio', 'workspace']);
    const html = (await mount()).innerHTML;
    expect(html).toContain('Market Data'); // stocks
    expect(html).toContain('Watchlists'); // watchlist
    expect(html).toContain('Portfolio'); // get_portfolio
    expect(html).toContain('Notes &amp; Views'); // workspace
  });

  it('renders the empty state when no tools ran', async () => {
    const html = (await mount()).innerHTML;
    expect(html).toContain('No data sources used yet');
  });
});

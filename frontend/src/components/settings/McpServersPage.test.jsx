import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import McpServersPage from './McpServersPage';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<McpServersPage />);
  });
  return {
    container,
    unmount: async () => {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    },
  };
}

describe('McpServersPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('lists configured MCP servers and tests a server connection', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            slug: 'broker-http',
            name: 'Broker HTTP',
            description: 'Live broker analytics',
            transport: 'http',
            url: 'https://mcp.example.com',
            enabled: true,
            is_builtin: false,
          },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ok: true,
          slug: 'broker-http',
          tool_count: 2,
          tools: [
            { name: 'mcp__broker-http__chain', description: 'Options chain' },
            { name: 'mcp__broker-http__greeks', description: 'Greeks' },
          ],
        }),
      });

    const view = await mount();
    expect(view.container.textContent).toContain('Broker HTTP');
    expect(view.container.textContent).toContain('https://mcp.example.com');

    const testBtn = view.container.querySelector('button[aria-label="Test Broker HTTP"]');
    await act(async () => {
      testBtn.click();
    });
    expect(view.container.textContent).toContain('2 tools discovered');
    expect(view.container.textContent).toContain('mcp__broker-http__chain');
    await view.unmount();
  });
});

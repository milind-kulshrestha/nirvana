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
    vi.stubGlobal('open', vi.fn());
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
          'broker-http': { connected: false, expired: false },
        }),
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

  it('surfaces OAuth Sign in CTA when test returns auth_required and starts OAuth flow', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            slug: 'ibkr',
            name: 'IBKR',
            description: 'Interactive Brokers MCP',
            transport: 'http',
            url: 'https://api.ibkr.com/v1/api/mcp-public',
            enabled: true,
            is_builtin: false,
          },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ibkr: { connected: false, expired: false },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ok: false,
          slug: 'ibkr',
          tool_count: 0,
          tools: [],
          error: 'Authentication required',
          auth_required: true,
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          slug: 'ibkr',
          authorization_url: 'https://auth.ibkr.com/oauth/authorize?state=xyz',
          state: 'xyz',
        }),
      });

    const view = await mount();
    const testBtn = view.container.querySelector('button[aria-label="Test IBKR"]');
    await act(async () => {
      testBtn.click();
    });
    expect(view.container.textContent).toContain('Sign in with OAuth');

    const connectBtn = view.container.querySelector('button[aria-label="Connect OAuth IBKR"]');
    await act(async () => {
      connectBtn.click();
    });
    expect(window.open).toHaveBeenCalledWith(
      'https://auth.ibkr.com/oauth/authorize?state=xyz',
      '_blank',
    );
    expect(view.container.textContent).toContain('Complete sign-in in your browser');
    await view.unmount();
  });

  it('shows oauth connected badge and disconnects OAuth', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            slug: 'ibkr',
            name: 'IBKR',
            description: 'Interactive Brokers MCP',
            transport: 'http',
            url: 'https://api.ibkr.com/v1/api/mcp-public',
            enabled: true,
            is_builtin: false,
          },
        ],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ibkr: { connected: true, expired: false, has_refresh_token: true },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ slug: 'ibkr', disconnected: true, removed: true }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          ibkr: { connected: false, expired: false },
        }),
      });

    const view = await mount();
    expect(view.container.textContent).toContain('oauth connected');

    const disconnectBtn = view.container.querySelector(
      'button[aria-label="Disconnect OAuth IBKR"]',
    );
    await act(async () => {
      disconnectBtn.click();
    });
    expect(view.container.textContent).not.toContain('oauth connected');
    await view.unmount();
  });
});

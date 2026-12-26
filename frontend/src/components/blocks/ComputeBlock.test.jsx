import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import ComputeBlock from './ComputeBlock';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mount(element) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(element);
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

describe('ComputeBlock', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders inert placeholder when no script is configured', async () => {
    const view = await mount(<ComputeBlock block={{ kind: 'compute', label: 'RRS spread' }} />);
    expect(view.container.textContent).toContain('Compute block');
    expect(view.container.textContent).toContain('RRS spread');
    expect(globalThis.fetch).not.toHaveBeenCalled();
    await view.unmount();
  });

  it('executes script and renders returned structured block via renderNested', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        status: 'ok',
        script: 'intl-rs',
        tier: 'A',
        duration_ms: 48,
        cached: false,
        block: { kind: 'table', columns: ['ETF'], rows: [{ ETF: 'EFA' }] },
        stdout: '',
        stderr: '',
      }),
    });

    const view = await mount(
      <ComputeBlock
        block={{
          kind: 'compute',
          script: 'intl-rs',
          label: 'International ETF RS',
          params: { benchmark: 'SPY' },
        }}
        renderNested={(b) => (
          <div data-testid="nested-block" data-kind={b.kind}>
            {JSON.stringify(b)}
          </div>
        )}
      />,
    );

    const nested = view.container.querySelector('[data-testid="nested-block"]');
    expect(nested).toBeTruthy();
    expect(nested.getAttribute('data-kind')).toBe('table');
    expect(view.container.textContent).toContain('International ETF RS');

    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        status: 'ok',
        script: 'intl-rs',
        tier: 'A',
        duration_ms: 35,
        cached: false,
        block: { kind: 'table', columns: ['ETF'], rows: [{ ETF: 'EEM' }] },
        stdout: '',
        stderr: '',
      }),
    });

    const btn = view.container.querySelector('button[aria-label="Refresh compute block"]');
    await act(async () => {
      btn.click();
    });
    expect(globalThis.fetch).toHaveBeenCalledTimes(2);
    const secondBody = JSON.parse(globalThis.fetch.mock.calls[1][1].body);
    expect(secondBody.refresh).toBe(true);
    await view.unmount();
  });

  it('renders Tier-B blocked notice clearly', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        status: 'blocked',
        script: 'net-job',
        tier: 'B',
        capabilities: ['network'],
        error: 'Tier B scripts require explicit approval and cannot auto-run in a view.',
      }),
    });

    const view = await mount(<ComputeBlock block={{ kind: 'compute', script: 'net-job' }} />);
    expect(view.container.textContent).toContain('Tier B');
    expect(view.container.textContent).toContain('network');
    await view.unmount();
  });
});

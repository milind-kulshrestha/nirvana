import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import useBindings from './useBindings';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const QUOTE = { source: 'quote', symbol: 'NVDA' };

// Minimal hook harness (no @testing-library in this repo): render a probe
// component and capture the hook's latest return value.
function mountHook(initialBindings) {
  const container = document.createElement('div');
  const root = createRoot(container);
  const state = { current: null };

  function Probe({ bindings }) {
    const s = useBindings(bindings);
    React.useEffect(() => {
      state.current = s;
    });
    return null;
  }

  const render = (bindings) =>
    act(async () => {
      root.render(React.createElement(Probe, { bindings }));
    });

  return { state, render, unmount: () => act(async () => root.unmount()), initial: render(initialBindings) };
}

describe('useBindings', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('returns empty results without fetching when bindings is empty', async () => {
    const { state, initial, unmount } = mountHook([]);
    await initial;
    expect(state.current.results).toEqual([]);
    expect(state.current.loading).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
    await unmount();
  });

  it('resolves a batch index-aligned with the request', async () => {
    const envelopes = [
      { data: { price: 120 }, meta: { source: 'yfinance' } },
      { data: null, meta: { error: 'unknown binding source' } },
    ];
    fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ results: envelopes }),
    });

    const bindings = [QUOTE, { source: 'nope', symbol: 'X' }];
    const { state, initial, unmount } = mountHook(bindings);
    await initial;

    expect(state.current.loading).toBe(false);
    expect(state.current.results).toEqual(envelopes);
    expect(state.current.error).toBeNull();
    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, opts] = fetch.mock.calls[0];
    expect(url).toContain('/api/bindings/resolve');
    expect(JSON.parse(opts.body)).toEqual({ bindings });
    await unmount();
  });

  it('surfaces a hook-level error on HTTP failure, results stay null', async () => {
    fetch.mockResolvedValueOnce({
      ok: false,
      status: 500,
      json: async () => ({ detail: 'boom' }),
    });

    const { state, initial, unmount } = mountHook([QUOTE]);
    await initial;

    expect(state.current.loading).toBe(false);
    expect(state.current.error).toBe('boom');
    expect(state.current.results).toBeNull();
    await unmount();
  });

  it('does not refetch when an identical bindings array is passed again', async () => {
    fetch.mockResolvedValue({ ok: true, json: async () => ({ results: [{}] }) });

    const { state, render, initial, unmount } = mountHook([QUOTE]);
    await initial;
    expect(fetch).toHaveBeenCalledTimes(1);

    await render([{ ...QUOTE }]); // fresh identity, same content
    expect(state.current.loading).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    await unmount();
  });
});

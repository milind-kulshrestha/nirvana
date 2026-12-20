import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import useAlertNotifications from './useAlertNotifications';
import { toast } from 'sonner';

// sonner is the in-app toast fallback surface; mock it so we can assert the
// web-mode delivery path without a real Toaster.
vi.mock('sonner', () => ({ toast: vi.fn(), Toaster: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const armed = (id, last_triggered_at) => ({
  id,
  status: 'armed',
  message: `alert ${id}`,
  last_triggered_at,
});

// Minimal hook harness (no @testing-library in this repo), mirroring
// useBindings.test.js — render a probe inside a router and drive timers.
function mountHook(options) {
  const container = document.createElement('div');
  const root = createRoot(container);
  function Probe() {
    useAlertNotifications(options);
    return null;
  }
  act(() => {
    root.render(React.createElement(MemoryRouter, null, React.createElement(Probe)));
  });
  return () => act(() => root.unmount());
}

describe('useAlertNotifications', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    toast.mockClear();
    // Not Tauri: web mode, so the native path is skipped and delivery is a toast.
    delete window.__TAURI_INTERNALS__;
    delete window.__TAURI__;
  });

  afterEach(() => {
    vi.useRealTimers();
    delete globalThis.fetch;
  });

  it('polls GET /api/alerts with credentials on mount', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => [] });

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);

    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/alerts'),
      expect.objectContaining({ credentials: 'include' }),
    );
    unmount();
  });

  it('seeds on the first poll then toasts a newly-fired alert on the next poll', async () => {
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => [armed(1, '2026-07-01T10:00:00Z')] })
      .mockResolvedValueOnce({ ok: true, json: async () => [armed(1, '2026-07-01T11:00:00Z')] });

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0); // initial seed poll — no toast
    expect(toast).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1000); // second poll — repeat alert re-fired
    expect(toast).toHaveBeenCalledWith('alert 1', expect.objectContaining({ description: expect.any(String) }));
    unmount();
  });

  it('does not throw or toast when a poll fetch fails', async () => {
    globalThis.fetch = vi.fn().mockRejectedValue(new Error('network'));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);

    expect(toast).not.toHaveBeenCalled();
    unmount();
  });
});

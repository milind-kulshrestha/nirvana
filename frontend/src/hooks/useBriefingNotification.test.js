import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import useBriefingNotification from './useBriefingNotification';
import { getLastNotificationRoute, setLastNotificationRoute } from '../lib/notificationRouter';
import { toast } from 'sonner';

vi.mock('sonner', () => ({ toast: vi.fn(), Toaster: () => null }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const latest = (status, completed_at) => ({
  ok: true,
  json: async () => ({
    run_date: '2026-07-06',
    status,
    completed_at,
    view_slug: 'daily-briefing',
  }),
});

function mountHook(options) {
  const container = document.createElement('div');
  const root = createRoot(container);
  function Probe() {
    useBriefingNotification(options);
    return null;
  }
  act(() => {
    root.render(React.createElement(MemoryRouter, null, React.createElement(Probe)));
  });
  return () => act(() => root.unmount());
}

describe('useBriefingNotification', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    toast.mockClear();
    setLastNotificationRoute('/alerts');
    delete window.__TAURI_INTERNALS__;
    delete window.__TAURI__;
  });

  afterEach(() => {
    vi.useRealTimers();
    delete globalThis.fetch;
  });

  it('polls GET /api/briefing/latest with credentials on mount', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(latest(null, null));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);

    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/briefing/latest'),
      expect.objectContaining({ credentials: 'include' }),
    );
    unmount();
  });

  it('seeds on the first poll, then toasts when completed_at advances', async () => {
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(latest('completed', '2026-07-05T10:45:00Z'))
      .mockResolvedValueOnce(latest('completed', '2026-07-06T10:45:00Z'));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0); // seed — yesterday's run must not notify
    expect(toast).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1000); // today's run completes
    expect(toast).toHaveBeenCalledTimes(1);
    expect(getLastNotificationRoute()).toBe('/views/daily-briefing');
    unmount();
  });

  it('does not notify for a failed run', async () => {
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(latest(null, null))
      .mockResolvedValueOnce(latest('failed', '2026-07-06T10:45:00Z'));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(1000);
    expect(toast).not.toHaveBeenCalled();
    unmount();
  });

  it('does not re-notify when completed_at is unchanged', async () => {
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(latest(null, null))
      .mockResolvedValue(latest('completed', '2026-07-06T10:45:00Z'));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(1000);
    await vi.advanceTimersByTimeAsync(1000);
    expect(toast).toHaveBeenCalledTimes(1);
    unmount();
  });

  it('does not throw or toast when the poll fails', async () => {
    globalThis.fetch = vi.fn().mockRejectedValue(new Error('network'));

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);
    expect(toast).not.toHaveBeenCalled();
    unmount();
  });
});

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { createRoot } from 'react-dom/client';
import { act } from 'react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('sonner', () => ({ toast: vi.fn() }));
vi.mock('../lib/sendNativeNotification', () => ({
  sendNativeNotification: vi.fn().mockResolvedValue(false),
}));

import { toast } from 'sonner';
import useInboxStore from '../stores/inboxStore';
import useWorkspacePulse from './useWorkspacePulse';

function Harness({ intervalMs }) {
  useWorkspacePulse({ intervalMs });
  return null;
}

function mountHook({ intervalMs }) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(
      <MemoryRouter>
        <Harness intervalMs={intervalMs} />
      </MemoryRouter>,
    );
  });
  return () => {
    act(() => root.unmount());
    container.remove();
  };
}

describe('useWorkspacePulse', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    toast.mockClear();
    delete window.__TAURI_INTERNALS__;
    delete window.__TAURI__;
    useInboxStore.setState({ pulse: null, loading: false, error: null });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('seeds on first pulse and notifies only on newly arrived unread items', async () => {
    const fetchPulse = vi
      .fn()
      .mockResolvedValueOnce({
        unread_count: 1,
        inbox: [{ id: 10, kind: 'alert_triggered', title: 'Old alert', status: 'unread' }],
        latest_briefing: { status: 'completed', completed_at: '2026-12-20T08:00:00Z' },
      })
      .mockResolvedValueOnce({
        unread_count: 2,
        inbox: [
          { id: 11, kind: 'alert_triggered', title: 'NVDA crossed $150', status: 'unread' },
          { id: 10, kind: 'alert_triggered', title: 'Old alert', status: 'unread' },
        ],
        latest_briefing: { status: 'completed', completed_at: '2026-12-20T08:00:00Z' },
      });
    useInboxStore.setState({ fetchPulse });

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);
    expect(toast).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1000);
    expect(toast).toHaveBeenCalledTimes(1);
    expect(toast).toHaveBeenCalledWith(
      'NVDA crossed $150',
      expect.objectContaining({ description: 'Alert triggered' }),
    );
    unmount();
  });

  it('notifies when latest_briefing.completed_at advances without a briefing_ready inbox item', async () => {
    const fetchPulse = vi
      .fn()
      .mockResolvedValueOnce({
        unread_count: 0,
        inbox: [],
        latest_briefing: { status: 'completed', completed_at: '2026-12-19T08:00:00Z' },
      })
      .mockResolvedValueOnce({
        unread_count: 0,
        inbox: [],
        latest_briefing: { status: 'completed', completed_at: '2026-12-20T08:00:00Z' },
      });
    useInboxStore.setState({ fetchPulse });

    const unmount = mountHook({ intervalMs: 1000 });
    await vi.advanceTimersByTimeAsync(0);
    expect(toast).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1000);
    expect(toast).toHaveBeenCalledWith(
      'Your morning briefing is ready',
      expect.objectContaining({ description: 'Daily briefing' }),
    );
    unmount();
  });
});

import { describe, it, expect, vi } from 'vitest';
import { notifyFiredAlert } from './notifyFiredAlert';

// Orchestrates delivery for one fired alert (#80): try the native OS
// notification; if it's unavailable (web mode) or denied, degrade to an in-app
// toast without crashing. `sendNative`/`showToast` are injected so this is
// testable without the Tauri or sonner packages.

const alert = { id: 7, message: 'AAPL crossed $200', last_triggered_at: '2026-07-01T10:00:00Z' };

describe('notifyFiredAlert', () => {
  it('uses the native notification when it succeeds', async () => {
    const sendNative = vi.fn().mockResolvedValue(true);
    const showToast = vi.fn();

    const via = await notifyFiredAlert(alert, { sendNative, showToast });

    expect(via).toBe('native');
    expect(sendNative).toHaveBeenCalledWith(alert);
    expect(showToast).not.toHaveBeenCalled();
  });

  it('falls back to a toast when the OS permission is denied', async () => {
    const sendNative = vi.fn().mockResolvedValue(false);
    const showToast = vi.fn();

    const via = await notifyFiredAlert(alert, { sendNative, showToast });

    expect(via).toBe('toast');
    expect(showToast).toHaveBeenCalledWith(alert);
  });

  it('falls back to a toast (no crash) when native delivery throws', async () => {
    const sendNative = vi.fn().mockRejectedValue(new Error('no Tauri API'));
    const showToast = vi.fn();

    const via = await notifyFiredAlert(alert, { sendNative, showToast });

    expect(via).toBe('toast');
    expect(showToast).toHaveBeenCalledWith(alert);
  });
});

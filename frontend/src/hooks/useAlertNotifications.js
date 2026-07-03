import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { API_BASE } from '../config';
import { isTauri } from '../lib/isTauri';
import { runAlertPoll } from '../lib/alertNotifications';
import { notifyFiredAlert } from '../lib/notifyFiredAlert';
import { sendNativeNotification } from '../lib/sendNativeNotification';

// Poll-based alert notification delivery (#80). Every `intervalMs`, fetch the
// user's alerts and raise a notification for any that newly fired (keyed off
// `last_triggered_at` advancing — see lib/alertNotifications). Native OS
// notification on desktop, in-app toast fallback in web mode or when the OS
// permission is denied.
const POLL_INTERVAL_MS = 30_000;

export default function useAlertNotifications({ intervalMs = POLL_INTERVAL_MS } = {}) {
  const navigate = useNavigate();
  const watermarks = useRef(null);

  useEffect(() => {
    let cancelled = false;
    let unlisten;

    const fetchAlerts = async () => {
      const res = await fetch(`${API_BASE}/api/alerts`, { credentials: 'include' });
      if (!res.ok) throw new Error(`alerts poll failed: ${res.status}`);
      return res.json();
    };

    const notify = (alert) =>
      notifyFiredAlert(alert, {
        sendNative: sendNativeNotification,
        showToast: (a) => toast(a.message, { description: 'Alert triggered' }),
      });

    const tick = async () => {
      const next = await runAlertPoll({
        fetchAlerts,
        prevWatermarks: watermarks.current,
        notify,
      });
      if (!cancelled) watermarks.current = next;
    };

    tick();
    const id = setInterval(tick, intervalMs);

    // Desktop only: clicking a notification focuses the window and opens /alerts.
    if (isTauri()) {
      import('@tauri-apps/plugin-notification')
        .then(({ onAction }) =>
          onAction(async () => {
            const { getCurrentWindow } = await import('@tauri-apps/api/window');
            await getCurrentWindow().setFocus();
            navigate('/alerts');
          }),
        )
        .then((u) => {
          if (cancelled) u();
          else unlisten = u;
        })
        .catch(() => {});
    }

    return () => {
      cancelled = true;
      clearInterval(id);
      if (unlisten) unlisten();
    };
  }, [intervalMs, navigate]);
}

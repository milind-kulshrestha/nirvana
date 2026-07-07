import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { API_BASE } from '../config';
import { setLastNotificationRoute } from '../lib/notificationRouter';
import { notifyFiredAlert } from '../lib/notifyFiredAlert';
import { sendNativeNotification } from '../lib/sendNativeNotification';

// Morning briefing notification (#98): poll /api/briefing/latest, seed a
// watermark on the first poll, and notify once when a run's completed_at
// advances. Near-clone of useAlertNotifications; notification clicks route
// through the shared notificationRouter (its onAction listener is registered
// by useAlertNotifications, mounted alongside this hook in Workspace).
const POLL_INTERVAL_MS = 60_000;
const BRIEFING_ROUTE = '/views/daily-briefing';

export default function useBriefingNotification({ intervalMs = POLL_INTERVAL_MS } = {}) {
  const navigate = useNavigate();
  const watermark = useRef({ seeded: false, ts: null });

  useEffect(() => {
    let cancelled = false;

    const notify = () => {
      setLastNotificationRoute(BRIEFING_ROUTE);
      return notifyFiredAlert(
        { message: 'Your morning briefing is ready' },
        {
          sendNative: sendNativeNotification,
          showToast: (n) =>
            toast(n.message, {
              description: 'Daily briefing',
              action: { label: 'Open', onClick: () => navigate(BRIEFING_ROUTE) },
            }),
        },
      );
    };

    const tick = async () => {
      let latest;
      try {
        const res = await fetch(`${API_BASE}/api/briefing/latest`, {
          credentials: 'include',
        });
        if (!res.ok) return;
        latest = await res.json();
      } catch {
        return; // flaky poll — keep the watermark, try again next tick
      }
      if (cancelled) return;

      const ts = latest.completed_at ?? null;
      const prev = watermark.current;
      const fired =
        prev.seeded && latest.status === 'completed' && ts && ts !== prev.ts;
      watermark.current = { seeded: true, ts: ts ?? prev.ts };
      if (fired) await notify();
    };

    tick();
    const id = setInterval(tick, intervalMs);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [intervalMs, navigate]);
}

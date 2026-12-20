import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import useInboxStore from '../stores/inboxStore';
import { isTauri } from '../lib/isTauri';
import { getLastNotificationRoute, setLastNotificationRoute } from '../lib/notificationRouter';
import { notifyFiredAlert } from '../lib/notifyFiredAlert';
import { sendNativeNotification } from '../lib/sendNativeNotification';

const PULSE_POLL_MS = 30_000;
const BRIEFING_ROUTE = '/views/daily-briefing';

function routeForInboxItem(item) {
  if (item.kind === 'briefing_ready') return BRIEFING_ROUTE;
  if (item.view_slug) return `/views/${item.view_slug}`;
  if (item.kind === 'alert_triggered') return '/alerts';
  return '/';
}

function descriptionForInboxItem(item) {
  switch (item.kind) {
    case 'alert_triggered':
      return 'Alert triggered';
    case 'alert_investigation':
      return 'Autonomous investigation';
    case 'briefing_ready':
      return 'Daily briefing';
    case 'workflow_completed':
      return 'Scheduled report';
    case 'outcome_review':
      return 'Signal outcome review';
    default:
      return 'Companion update';
  }
}

/**
 * Single unified background poller for Workspace.
 *
 * Replaces separate alert, briefing, and pulse intervals with one `/api/inbox/pulse`
 * poll: keeps `inboxStore` fresh and surfaces newly arrived unread inbox items or
 * newly completed daily briefings via native OS notification (Tauri) or toast (web).
 */
export default function useWorkspacePulse({ intervalMs = PULSE_POLL_MS } = {}) {
  const navigate = useNavigate();
  const fetchPulse = useInboxStore((s) => s.fetchPulse);
  const stateRef = useRef({
    seeded: false,
    seenInboxIds: new Set(),
    briefingCompletedAt: null,
  });

  useEffect(() => {
    let cancelled = false;
    let unlisten;

    const deliver = async ({ title, description, route }) => {
      setLastNotificationRoute(route);
      await notifyFiredAlert(
        { message: title },
        {
          sendNative: sendNativeNotification,
          showToast: (n) =>
            toast(n.message, {
              description,
              action: { label: 'Open', onClick: () => navigate(route) },
            }),
        },
      );
    };

    const tick = async () => {
      const data = await fetchPulse();
      if (cancelled || !data) return;

      const items = Array.isArray(data.inbox) ? data.inbox : [];
      const briefing = data.latest_briefing;
      const briefingTs =
        briefing && briefing.status === 'completed' ? briefing.completed_at ?? null : null;

      const prev = stateRef.current;
      if (!prev.seeded) {
        prev.seeded = true;
        prev.seenInboxIds = new Set(items.map((i) => i.id));
        prev.briefingCompletedAt = briefingTs;
        return;
      }

      const newlyArrived = items.filter(
        (item) => item.status === 'unread' && !prev.seenInboxIds.has(item.id),
      );
      for (const item of items) {
        prev.seenInboxIds.add(item.id);
      }

      let notifiedBriefingViaInbox = false;
      for (const item of newlyArrived) {
        if (item.kind === 'briefing_ready') notifiedBriefingViaInbox = true;
        await deliver({
          title: item.title || 'New companion update',
          description: item.summary || descriptionForInboxItem(item),
          route: routeForInboxItem(item),
        });
      }

      if (
        briefingTs &&
        briefingTs !== prev.briefingCompletedAt &&
        !notifiedBriefingViaInbox
      ) {
        await deliver({
          title: 'Your morning briefing is ready',
          description: 'Daily briefing',
          route: BRIEFING_ROUTE,
        });
      }
      if (briefingTs) {
        prev.briefingCompletedAt = briefingTs;
      }
    };

    tick();
    const id = setInterval(tick, intervalMs);

    if (isTauri()) {
      import('@tauri-apps/plugin-notification')
        .then(({ onAction }) =>
          onAction(async () => {
            const { getCurrentWindow } = await import('@tauri-apps/api/window');
            await getCurrentWindow().setFocus();
            navigate(getLastNotificationRoute());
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
  }, [fetchPulse, intervalMs, navigate]);
}

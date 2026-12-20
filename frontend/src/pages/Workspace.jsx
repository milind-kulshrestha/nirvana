import { Outlet, useLocation } from 'react-router-dom';
import { Suspense, useEffect } from 'react';
import { Toaster } from 'sonner';
import LeftSidebar from '../components/layout/LeftSidebar';
import GlobalTopNav from '../components/layout/GlobalTopNav';
import PillarSubNav from '../components/layout/PillarSubNav';
import AgentDrawer from '../components/layout/AgentDrawer';
import CommandPalette from '../components/CommandPalette';
import ErrorBoundary from '../components/ErrorBoundary';
import useAlertNotifications from '../hooks/useAlertNotifications';
import useBriefingNotification from '../hooks/useBriefingNotification';
import useInboxStore from '../stores/inboxStore';

const PULSE_POLL_MS = 30_000;

export default function Workspace() {
  // Poll fired alerts and surface them (native OS notification / toast) — #80.
  useAlertNotifications();
  // Poll the daily briefing and announce a fresh one — #98.
  useBriefingNotification();
  const fetchPulse = useInboxStore((s) => s.fetchPulse);
  const location = useLocation();

  useEffect(() => {
    fetchPulse();
    const id = setInterval(fetchPulse, PULSE_POLL_MS);
    return () => clearInterval(id);
  }, [fetchPulse]);

  return (
    <div className="flex h-screen w-screen overflow-hidden">
      <LeftSidebar />
      <div className="flex-1 min-w-0 flex flex-col bg-background obsidian-grid-bg">
        <GlobalTopNav />
        <PillarSubNav />
        <div className="flex-1 min-h-0 flex overflow-hidden">
          <main className="flex-1 min-w-0 overflow-auto">
            {/* P3 (#114): a soft 120ms fade on route mount so navigation never
                hard-snaps. Keyed on pathname so each route re-triggers it. */}
            <ErrorBoundary>
              <Suspense fallback={null}>
                <div key={location.pathname} className="h-full animate-in fade-in duration-[120ms]">
                  <Outlet />
                </div>
              </Suspense>
            </ErrorBoundary>
          </main>
          <AgentDrawer />
        </div>
      </div>
      <CommandPalette />
      <Toaster richColors closeButton position="bottom-right" />
    </div>
  );
}

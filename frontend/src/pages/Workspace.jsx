import { Outlet, useLocation } from 'react-router-dom';
import { Suspense } from 'react';
import { Toaster } from 'sonner';
import LeftSidebar from '../components/layout/LeftSidebar';
import GlobalTopNav from '../components/layout/GlobalTopNav';
import CommandPalette from '../components/CommandPalette';
import ErrorBoundary from '../components/ErrorBoundary';
import useAlertNotifications from '../hooks/useAlertNotifications';
import useBriefingNotification from '../hooks/useBriefingNotification';

export default function Workspace() {
  // Poll fired alerts and surface them (native OS notification / toast) — #80.
  useAlertNotifications();
  // Poll the daily briefing and announce a fresh one — #98.
  useBriefingNotification();
  const location = useLocation();

  return (
    <div className="flex h-screen w-screen overflow-hidden">
      <LeftSidebar />
      <div className="flex-1 min-w-0 flex flex-col bg-background/80">
        <GlobalTopNav />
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
      </div>
      <CommandPalette />
      <Toaster richColors closeButton position="bottom-right" />
    </div>
  );
}

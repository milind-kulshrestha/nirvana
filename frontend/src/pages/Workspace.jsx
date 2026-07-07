import { Outlet } from 'react-router-dom';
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

  return (
    <div className="flex h-screen w-screen overflow-hidden">
      <LeftSidebar />
      <div className="flex-1 min-w-0 flex flex-col bg-background/80">
        <GlobalTopNav />
        <main className="flex-1 min-w-0 overflow-auto">
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
      <CommandPalette />
      <Toaster richColors closeButton position="bottom-right" />
    </div>
  );
}

import { Outlet, useLocation } from 'react-router-dom';
import { Suspense } from 'react';
import { Toaster } from 'sonner';
import LeftSidebar from '../components/layout/LeftSidebar';
import GlobalTopNav from '../components/layout/GlobalTopNav';
import PillarSubNav from '../components/layout/PillarSubNav';
import AgentDrawer from '../components/layout/AgentDrawer';
import CommandPalette from '../components/CommandPalette';
import ErrorBoundary from '../components/ErrorBoundary';
import useWorkspacePulse from '../hooks/useWorkspacePulse';

export default function Workspace() {
  // Unified background pulse: refreshes inbox/attention counts and surfaces
  // newly arrived alerts, investigations, workflows, and briefings.
  useWorkspacePulse();
  const location = useLocation();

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
                <div key={location.pathname} className="h-full animate-in fade-in duration-fast">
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

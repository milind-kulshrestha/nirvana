import { Outlet } from 'react-router-dom';
import LeftSidebar from '../components/layout/LeftSidebar';
import GlobalTopNav from '../components/layout/GlobalTopNav';
import CommandPalette from '../components/CommandPalette';
import ErrorBoundary from '../components/ErrorBoundary';

export default function Workspace() {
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
    </div>
  );
}

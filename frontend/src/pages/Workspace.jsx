import { Outlet } from 'react-router-dom';
import LeftSidebar from '../components/layout/LeftSidebar';
import CommandPalette from '../components/CommandPalette';
import ErrorBoundary from '../components/ErrorBoundary';

export default function Workspace() {
  return (
    <div className="flex h-screen w-screen overflow-hidden">
      <LeftSidebar />
      <main className="flex-1 min-w-0 overflow-auto">
        <ErrorBoundary>
          <Outlet />
        </ErrorBoundary>
      </main>
      <CommandPalette />
    </div>
  );
}

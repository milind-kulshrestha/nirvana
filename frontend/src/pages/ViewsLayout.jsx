import { useEffect } from 'react';
import { NavLink, Navigate, Outlet } from 'react-router-dom';
import { LayoutDashboard } from 'lucide-react';
import useFilesStore from '../stores/filesStore';

function tabClasses(active) {
  const base = `inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium
    transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`;
  return active
    ? `${base} bg-primary/15 text-primary border border-primary/40`
    : `${base} border border-transparent text-muted-foreground hover:text-foreground hover:bg-muted/60`;
}

// Tabbed shell for the rendered Views surface. The tab strip lists every saved
// view (from the files store) and the active tab's dashboard renders in the
// Outlet via the nested `/views/:slug` → ViewPage route, reusing ViewPage as-is.
export default function ViewsLayout() {
  const views = useFilesStore((s) => s.views);
  const loadKind = useFilesStore((s) => s.loadKind);

  // Keep the strip in sync with the store even when the sidebar hasn't loaded
  // (e.g. deep-linking straight to /views). loadKind is idempotent.
  useEffect(() => {
    loadKind('views');
  }, [loadKind]);

  return (
    <div className="flex h-full flex-col">
      {views.length > 0 && (
        <div
          role="tablist"
          aria-label="Views"
          className="flex items-center gap-1.5 overflow-x-auto border-b border-border/70 bg-background/85 px-4 py-2"
        >
          {views.map((v) => (
            <NavLink
              key={v.slug}
              to={`/views/${v.slug}`}
              role="tab"
              className={({ isActive }) => tabClasses(isActive)}
            >
              {v.name || v.slug}
            </NavLink>
          ))}
        </div>
      )}
      <div className="min-h-0 flex-1">
        <Outlet />
      </div>
    </div>
  );
}

// The `/views` index: select the first view, or show an empty state.
export function ViewsIndex() {
  const views = useFilesStore((s) => s.views);

  if (views.length > 0) {
    return <Navigate to={views[0].slug} replace />;
  }

  return (
    <div className="flex h-full items-center justify-center p-6">
      <div className="max-w-sm text-center text-sm text-muted-foreground">
        <LayoutDashboard
          className="mx-auto mb-3 h-8 w-8 text-muted-foreground/50"
          strokeWidth={1.5}
        />
        <p className="font-medium text-foreground">No views yet</p>
        <p className="mt-1">
          Ask the agent to build a view, or create one under Library → Views.
        </p>
      </div>
    </div>
  );
}

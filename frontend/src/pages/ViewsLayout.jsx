import { useCallback, useEffect, useState } from 'react';
import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom';
import { ArrowDown, ArrowUp, LayoutDashboard, Pencil, Settings, Trash2 } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import { selectedClasses } from '../lib/selectedState';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../components/ui/dialog';
import { Button } from '../components/ui/button';

const ORDER_KEY = 'nirvana_views_order';

function loadOrder() {
  try { return JSON.parse(localStorage.getItem(ORDER_KEY) ?? 'null') ?? []; }
  catch { return []; }
}

function applyOrder(views, order) {
  if (!order.length) return views;
  const idx = Object.fromEntries(order.map((s, i) => [s, i]));
  return [...views].sort((a, b) => {
    const ai = idx[a.slug] ?? views.indexOf(a);
    const bi = idx[b.slug] ?? views.indexOf(b);
    return ai - bi;
  });
}

function ViewNavItem({ view, isFirst, isLast, onMoveUp, onMoveDown, onDelete, onConfigure }) {
  return (
    <div className="group relative">
      <NavLink
        to={`/views/${view.slug}`}
        role="tab"
        className={({ isActive }) =>
          `flex w-full items-center rounded-md px-3 py-2 pr-20 text-sm font-medium
          transition-colors duration-150
          ${isActive ? selectedClasses : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'}`
        }
      >
        <span className="truncate">{view.name || view.slug}</span>
      </NavLink>
      <div
        className="pointer-events-none absolute inset-y-0 right-1 flex items-center gap-0.5
          opacity-0 transition-opacity duration-150
          group-hover:pointer-events-auto group-hover:opacity-100"
      >
        {!isFirst && (
          <button
            onClick={onMoveUp}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            title="Move up"
          >
            <ArrowUp className="h-3 w-3" strokeWidth={2.5} />
          </button>
        )}
        {!isLast && (
          <button
            onClick={onMoveDown}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            title="Move down"
          >
            <ArrowDown className="h-3 w-3" strokeWidth={2.5} />
          </button>
        )}
        <button
          onClick={onConfigure}
          className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          title={view.workflow ? 'Configure workflow' : 'Edit view'}
        >
          {view.workflow ? (
            <Settings className="h-3 w-3" strokeWidth={2.5} />
          ) : (
            <Pencil className="h-3 w-3" strokeWidth={2.5} />
          )}
        </button>
        <button
          onClick={onDelete}
          className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-destructive"
          title="Delete view"
        >
          <Trash2 className="h-3 w-3" strokeWidth={2.5} />
        </button>
      </div>
    </div>
  );
}

export default function ViewsLayout() {
  const views = useFilesStore((s) => s.views);
  const loadKind = useFilesStore((s) => s.loadKind);
  const deleteFile = useFilesStore((s) => s.deleteFile);
  const navigate = useNavigate();

  const [order, setOrder] = useState(loadOrder);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => { loadKind('views'); }, [loadKind]);

  const sorted = applyOrder(views, order);

  const moveUp = (slug) => {
    const slugs = sorted.map((v) => v.slug);
    const i = slugs.indexOf(slug);
    if (i <= 0) return;
    [slugs[i], slugs[i - 1]] = [slugs[i - 1], slugs[i]];
    localStorage.setItem(ORDER_KEY, JSON.stringify(slugs));
    setOrder(slugs);
  };

  const moveDown = (slug) => {
    const slugs = sorted.map((v) => v.slug);
    const i = slugs.indexOf(slug);
    if (i < 0 || i >= slugs.length - 1) return;
    [slugs[i], slugs[i + 1]] = [slugs[i + 1], slugs[i]];
    localStorage.setItem(ORDER_KEY, JSON.stringify(slugs));
    setOrder(slugs);
  };

  const handleDelete = useCallback(async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    const remaining = sorted.filter((v) => v.slug !== deleteTarget);
    try {
      await deleteFile('views', deleteTarget);
      setDeleteTarget(null);
      if (remaining.length) navigate(`/views/${remaining[0].slug}`, { replace: true });
      else navigate('/views', { replace: true });
    } finally {
      setDeleting(false);
    }
  }, [deleteTarget, deleteFile, sorted, navigate]);

  const confirmView = views.find((v) => v.slug === deleteTarget);

  return (
    <div className="flex h-full">
      {/* Left nav rail */}
      <aside className="flex w-60 shrink-0 flex-col border-r border-border/80 bg-surface-1">
        <div className="px-4 h-11 flex items-center justify-between border-b border-border/80">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.09em] text-muted-foreground">
            Views
          </span>
          {views.length > 0 && (
            <span className="font-mono text-[10.5px] tabular-nums text-muted-foreground bg-secondary px-1.5 py-0.5 rounded">
              {views.length}
            </span>
          )}
        </div>

        {views.length === 0 ? (
          <div className="flex flex-1 items-center justify-center px-4 py-8 text-center">
            <p className="text-xs leading-relaxed text-muted-foreground">
              No views yet.<br />Ask the agent to build one.
            </p>
          </div>
        ) : (
          <nav
            role="tablist"
            aria-label="Views"
            aria-orientation="vertical"
            className="flex-1 space-y-0.5 overflow-y-auto px-2 py-2"
          >
            {sorted.map((v, idx) => (
              <ViewNavItem
                key={v.slug}
                view={v}
                isFirst={idx === 0}
                isLast={idx === sorted.length - 1}
                onMoveUp={() => moveUp(v.slug)}
                onMoveDown={() => moveDown(v.slug)}
                onDelete={() => setDeleteTarget(v.slug)}
                onConfigure={() =>
                  navigate(v.workflow ? `/workflows/${v.slug}` : `/files/views/${v.slug}`)
                }
              />
            ))}
          </nav>
        )}
      </aside>

      {/* View content */}
      <div className="min-w-0 flex-1">
        <Outlet />
      </div>

      {/* Delete confirm */}
      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
      >
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete view?</DialogTitle>
            <DialogDescription>
              "{confirmView?.name || confirmView?.title || deleteTarget}" will be permanently
              deleted. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setDeleteTarget(null)}
              disabled={deleting}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              size="sm"
              onClick={handleDelete}
              disabled={deleting}
            >
              {deleting ? 'Deleting…' : 'Delete'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

// The `/views` index: redirect to first view, or show empty state.
export function ViewsIndex() {
  const views = useFilesStore((s) => s.views);

  if (views.length > 0) {
    return <Navigate to={views[0].slug} replace />;
  }

  return (
    <div className="flex h-full items-center justify-center p-6 obsidian-grid-bg">
      <div className="surface-card rounded-2xl p-10 max-w-md text-center">
        <div className="mx-auto mb-4 h-12 w-12 rounded-2xl bg-primary/12 ring-1 ring-inset ring-primary/30 flex items-center justify-center">
          <LayoutDashboard
            className="h-5 w-5 text-primary"
            strokeWidth={1.75}
          />
        </div>
        <p className="text-sm font-semibold text-foreground">No views yet</p>
        <p className="mt-1.5 text-xs text-muted-foreground leading-relaxed">
          Ask the agent to build a view, or create one under Library → Views.
        </p>
      </div>
    </div>
  );
}

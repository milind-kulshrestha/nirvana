import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Loader2, Pencil, RefreshCw, Settings } from 'lucide-react';
import { API_BASE } from '../config';
import BlockRenderer from '../components/blocks/BlockRenderer';
import {
  alignResolved,
  collectBlockBindings,
} from '../components/blocks/viewBindings';
import useBindings from '../hooks/useBindings';

export default function ViewPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const [view, setView] = useState(undefined); // undefined=first load, null=404
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState(false);

  const fetchView = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
      credentials: 'include',
    });
    if (res.status === 404) {
      setView(null);
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    setView(await res.json());
  }, [slug]);

  useEffect(() => {
    let cancelled = false;
    // P3 (#114): don't blank the view on slug change — keep the previous one
    // mounted (dimmed) so the tab switch never flashes a spinner/empty frame.
    setLoading(true);
    setError(null);
    (async () => {
      try {
        if (!cancelled) await fetchView();
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [slug, fetchView]);

  // Refresh: kick off the view's workflow run, poll to completion, re-fetch.
  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    setRefreshError(false);
    try {
      const startRes = await fetch(
        `${API_BASE}/api/files/views/${slug}/run`,
        { method: 'POST', credentials: 'include' },
      );
      if (!startRes.ok) throw new Error(`HTTP ${startRes.status}`);
      const { run_id } = await startRes.json();

      // Poll until the run is done. ponytail: fixed 1.5s interval; a
      // headless workflow run is coarse-grained, backoff isn't worth it.
      for (;;) {
        await new Promise((r) => setTimeout(r, 1500));
        const pollRes = await fetch(
          `${API_BASE}/api/files/views/${slug}/run/${run_id}`,
          { credentials: 'include' },
        );
        if (!pollRes.ok) throw new Error(`HTTP ${pollRes.status}`);
        const { status } = await pollRes.json();
        if (status === 'completed') break;
        if (status === 'failed') throw new Error('run failed');
      }
      await fetchView();
    } catch {
      setRefreshError(true);
    } finally {
      setRefreshing(false);
    }
  }, [slug, fetchView]);

  const { bindings, slots } = useMemo(
    () => collectBlockBindings(view?.blocks),
    [view],
  );
  const { results } = useBindings(bindings);
  const resolved = useMemo(
    () => alignResolved(view?.blocks, slots, results),
    [view, slots, results],
  );

  if (error) {
    return (
      <div className="p-6 text-sm text-destructive">
        Failed to load view: {error}
      </div>
    );
  }
  if (view === undefined) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
      </div>
    );
  }
  if (view === null) {
    return (
      <div className="p-6 text-sm text-muted-foreground italic">
        No view named “{slug}” — ask the agent to build one, or create it in
        the file browser.
      </div>
    );
  }

  return (
    <div className={`h-full overflow-y-auto bg-background transition-opacity duration-250 ${loading ? 'opacity-60' : 'opacity-100'}`}>
      <div className="max-w-3xl mx-auto px-6 py-6 space-y-4">
        {/* Header */}
        <div className="flex items-start gap-2">
          <div className="flex-1 min-w-0">
            <h1 className="text-lg font-semibold text-foreground truncate">
              {view.title}
            </h1>
            {view.description && (
              <p className="text-sm text-muted-foreground">{view.description}</p>
            )}
            {(view.subjects ?? []).length > 0 && (
              <div className="flex gap-1.5 mt-1.5">
                {view.subjects.map((sym) => (
                  <span
                    key={sym}
                    className="px-1.5 py-0.5 rounded bg-muted text-[10px] font-mono text-muted-foreground"
                  >
                    {sym}
                  </span>
                ))}
              </div>
            )}
          </div>
          {view.workflow && (
            <button
              data-testid="view-refresh"
              onClick={handleRefresh}
              disabled={refreshing}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
                transition-colors shrink-0 disabled:opacity-60
                ${refreshError ? 'text-destructive hover:bg-destructive/10' : 'text-foreground hover:bg-muted'}`}
              title={refreshError ? 'Refresh failed — retry' : 'Re-run this view’s workflow'}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`}
                strokeWidth={2}
              />
              {refreshError ? 'Failed' : 'Refresh'}
            </button>
          )}
          {/* Workflow views send you to the config page; the view itself is
              pure output. Plain views keep the raw-JSON escape hatch. */}
          {view.workflow ? (
            <button
              onClick={() => navigate(`/workflows/${slug}`)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
                text-foreground hover:bg-muted transition-colors shrink-0"
              title="Configure this workflow"
            >
              <Settings className="h-3.5 w-3.5" strokeWidth={2} />
              Configure
            </button>
          ) : (
            <button
              onClick={() => navigate(`/files/views/${slug}`)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
                text-foreground hover:bg-muted transition-colors shrink-0"
              title="Edit the view JSON"
            >
              <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
              Edit
            </button>
          )}
        </div>

        {/* Blocks */}
        {(view.blocks ?? []).map((block, i) => (
          <BlockRenderer key={i} block={block} resolved={resolved[i]} />
        ))}
      </div>
    </div>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { FlaskConical, RefreshCw, ShieldAlert, AlertTriangle } from 'lucide-react';
import { API_BASE } from '@/config';

// A `compute` block without `script` stays an inert placeholder for backward
// compatibility with legacy saved views. When `script` is set, it executes the
// saved Tier-A Python script via POST /api/bindings/compute and renders either
// its structured Nirvana block output (table/metric_grid/chart/markdown) or
// raw stdout cleanly inside an Obsidian surface card (Epic H4 / #204).
export default function ComputeBlock({ block, renderNested }) {
  const script = block?.script;
  const label = block?.label || script || 'Compute';
  const paramsJson = JSON.stringify(block?.params ?? null);

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(Boolean(script));
  const [fetchError, setFetchError] = useState(null);

  const runCompute = useCallback(
    async (refresh = false) => {
      if (!script) return;
      setLoading(true);
      setFetchError(null);
      try {
        const res = await fetch(`${API_BASE}/api/bindings/compute`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({
            script,
            params: JSON.parse(paramsJson),
            refresh,
          }),
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        setResult(await res.json());
      } catch (err) {
        setFetchError(err.message || 'Compute execution failed');
      } finally {
        setLoading(false);
      }
    },
    [script, paramsJson],
  );

  useEffect(() => {
    if (script) {
      runCompute(false);
    }
  }, [script, runCompute]);

  if (!script) {
    return (
      <div className="rounded-md border border-dashed border-border bg-muted/30 px-3 py-2.5 flex items-center gap-2">
        <FlaskConical
          className="h-4 w-4 text-muted-foreground shrink-0"
          strokeWidth={1.75}
        />
        <div className="text-xs text-muted-foreground">
          <span className="font-medium">Compute block</span> — reserved, not
          executed yet{block?.label ? `: ${block.label}` : ''}
        </div>
      </div>
    );
  }

  return (
    <div className="surface-card rounded-xl overflow-hidden">
      <div className="px-3.5 py-2.5 border-b border-border/75 bg-surface/40 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <FlaskConical className="h-3.5 w-3.5 text-primary shrink-0" strokeWidth={1.75} />
          <span className="text-xs font-semibold text-foreground truncate">{label}</span>
          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-secondary text-muted-foreground border border-border/60 shrink-0">
            {script}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {result?.duration_ms != null && (
            <span className="text-[10px] font-mono tabular-nums text-muted-foreground">
              {result.duration_ms}ms{result.cached ? ' · cached' : ''}
            </span>
          )}
          <button
            type="button"
            onClick={() => runCompute(true)}
            disabled={loading}
            aria-label="Refresh compute block"
            className="inline-flex items-center gap-1 rounded-md border border-border/80 bg-card px-2 py-1 text-[11px] text-muted-foreground hover:text-foreground hover:bg-accent transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin text-primary' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      <div className="p-3.5">
        {loading && !result && (
          <div className="h-16 rounded-lg bg-muted/40 animate-pulse" />
        )}

        {fetchError && (
          <div className="flex items-start gap-2 rounded-lg bg-destructive/10 border border-destructive/25 px-3 py-2 text-xs text-destructive">
            <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
            <span>{fetchError}</span>
          </div>
        )}

        {!fetchError && result?.status === 'blocked' && (
          <div className="flex items-start gap-2 rounded-lg bg-warning/10 border border-warning/25 px-3 py-2 text-xs text-warning">
            <ShieldAlert className="h-3.5 w-3.5 mt-0.5 shrink-0" />
            <div>
              <p className="font-medium">{result.error}</p>
              {result.capabilities?.length > 0 && (
                <p className="mt-0.5 text-[11px] font-mono opacity-90">
                  Requires: {result.capabilities.join(', ')}
                </p>
              )}
            </div>
          </div>
        )}

        {!fetchError && result?.status === 'error' && (
          <div className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-medium text-destructive">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>
                Script exited with {result.timed_out ? 'timeout' : `code ${result.exit_code}`}
              </span>
            </div>
            {result.stderr && (
              <pre className="text-[11px] font-mono bg-destructive/10 border border-destructive/20 rounded-lg p-2.5 overflow-x-auto text-destructive whitespace-pre-wrap">
                {result.stderr}
              </pre>
            )}
          </div>
        )}

        {!fetchError && result?.status === 'ok' && result.block && (
          renderNested ? (
            renderNested(result.block)
          ) : (
            <pre className="text-xs font-mono bg-surface/60 border border-border/60 rounded-lg p-3 overflow-x-auto text-foreground whitespace-pre-wrap">
              {JSON.stringify(result.block, null, 2)}
            </pre>
          )
        )}

        {!fetchError && result?.status === 'ok' && !result.block && (
          <pre className="text-xs font-mono bg-surface/60 border border-border/60 rounded-lg p-3 overflow-x-auto text-foreground whitespace-pre-wrap">
            {result.stdout || '(no output)'}
          </pre>
        )}
      </div>
    </div>
  );
}

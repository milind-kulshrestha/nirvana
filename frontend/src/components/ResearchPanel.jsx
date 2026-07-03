import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { API_BASE } from '../config';
import MarkdownBlock from './blocks/MarkdownBlock';
import MetricGridBlock from './blocks/MetricGridBlock';
import ExecArtifact from './canvas/blocks/artifacts/ExecArtifact';
import useBindings from '../hooks/useBindings';
import { collectBlockBindings, alignResolved } from './blocks/viewBindings';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';

// Conviction → badge styling (semantic tokens only).
const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success',
  medium: 'bg-primary/15 text-primary',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

// Research docs change rarely relative to tab clicks — cache per symbol for
// the session. `null` marks a confirmed 404 (no doc yet).
const docCache = new Map();

export default function ResearchPanel({ symbol }) {
  const cached = docCache.get(symbol);
  const [doc, setDoc] = useState(cached !== undefined ? cached : undefined);
  const [error, setError] = useState(null);
  // Monotonic request token so a stale in-flight fetch (after a symbol switch
  // or a forced refresh) can't overwrite a newer one.
  const reqIdRef = useRef(0);

  const loadDoc = useCallback(
    async (force) => {
      if (!force && docCache.has(symbol)) {
        setDoc(docCache.get(symbol));
        return;
      }
      const myReq = ++reqIdRef.current;
      if (!force) setDoc(undefined); // forced refresh keeps the old doc visible
      setError(null);
      try {
        const res = await fetch(
          `${API_BASE}/api/files/research/by-symbol/${encodeURIComponent(symbol)}`,
          { credentials: 'include' },
        );
        if (reqIdRef.current !== myReq) return;
        if (res.status === 404) {
          docCache.set(symbol, null);
          setDoc(null);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (reqIdRef.current !== myReq) return;
        docCache.set(symbol, data);
        setDoc(data);
      } catch (err) {
        if (reqIdRef.current === myReq) setError(err.message);
      }
    },
    [symbol],
  );

  // Initial / symbol-change load, cache-first.
  useEffect(() => {
    loadDoc(false);
  }, [loadDoc]);

  // The session docCache would otherwise serve a stale doc for the rest of the
  // session after the agent rewrites research via a confirmed action. Subscribe
  // to the refresh bus, evict this symbol's entry, and refetch (GH #24).
  useEffect(() => {
    const onStateChanged = (e) => {
      const resources = e?.detail?.resources;
      if (!Array.isArray(resources) || resources.includes('research')) {
        docCache.delete(symbol);
        loadDoc(true);
      }
    };
    window.addEventListener(STATE_CHANGED_EVENT, onStateChanged);
    return () => window.removeEventListener(STATE_CHANGED_EVENT, onStateChanged);
  }, [symbol, loadDoc]);

  // Research metrics share the metric_grid item schema, so resolve them through
  // the shared view-binding collector by wrapping them in a one-block view.
  const metrics = useMemo(() => doc?.metrics ?? [], [doc]);
  const gridBlock = useMemo(
    () => ({ kind: 'metric_grid', items: metrics }),
    [metrics],
  );
  const { bindings, slots } = useMemo(
    () => collectBlockBindings([gridBlock]),
    [gridBlock],
  );
  const { results } = useBindings(bindings);
  const resolved = useMemo(
    () =>
      alignResolved([gridBlock], slots, results)[0] ??
      new Array(metrics.length).fill(undefined),
    [gridBlock, slots, results, metrics.length],
  );

  if (error) {
    return (
      <p className="text-[12px] text-destructive italic py-4 text-center">
        Failed to load research: {error}
      </p>
    );
  }
  if (doc === undefined) {
    return (
      <div className="flex items-center justify-center h-32 text-[12px] text-muted-foreground animate-pulse">
        Loading research…
      </div>
    );
  }
  if (doc === null) {
    return (
      <p className="text-[12px] text-muted-foreground italic py-4 text-center">
        No research yet — ask the agent to research {symbol}.
      </p>
    );
  }

  return (
    <div className="space-y-3 text-left" onClick={(e) => e.stopPropagation()}>
      {/* Header: name · conviction badge · tags · last updated */}
      <div className="flex items-center gap-2 flex-wrap">
        {doc.name && (
          <span className="text-sm font-semibold text-foreground">{doc.name}</span>
        )}
        {doc.conviction && (
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider ${
              CONVICTION_STYLES[doc.conviction] || CONVICTION_STYLES.none
            }`}
          >
            {doc.conviction} conviction
          </span>
        )}
        {(doc.tags ?? []).map((tag) => (
          <span
            key={tag}
            className="px-1.5 py-0.5 rounded bg-muted text-[10px] text-muted-foreground"
          >
            {tag}
          </span>
        ))}
        <span className="flex-1" />
        {doc.last_updated && (
          <span className="text-[10px] text-muted-foreground">
            updated {doc.last_updated}
          </span>
        )}
      </div>

      {metrics.length > 0 && (
        <MetricGridBlock block={gridBlock} resolved={resolved} />
      )}

      <MarkdownBlock block={{ kind: 'markdown', content: doc.body || '' }} />

      {/* Pinned artifacts from an execute_python run (charts / tables), served
          from durable storage so they persist with the doc (issue #92). */}
      {(doc.artifacts ?? []).map((artifact, i) => (
        <ExecArtifact key={`${artifact.name}-${i}`} artifact={artifact} />
      ))}
    </div>
  );
}

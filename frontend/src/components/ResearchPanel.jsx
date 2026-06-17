import { useEffect, useMemo, useState } from 'react';
import { API_BASE } from '../config';
import MarkdownBlock from './blocks/MarkdownBlock';
import MetricGridBlock from './blocks/MetricGridBlock';
import useBindings from '../hooks/useBindings';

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

  useEffect(() => {
    if (docCache.has(symbol)) {
      setDoc(docCache.get(symbol));
      return;
    }
    let cancelled = false;
    setDoc(undefined);
    setError(null);
    (async () => {
      try {
        const res = await fetch(
          `${API_BASE}/api/files/research/by-symbol/${encodeURIComponent(symbol)}`,
          { credentials: 'include' },
        );
        if (res.status === 404) {
          docCache.set(symbol, null);
          if (!cancelled) setDoc(null);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        docCache.set(symbol, data);
        if (!cancelled) setDoc(data);
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  // Resolve only the metrics that carry live bindings, then re-align the
  // envelopes with the full items list for MetricGridBlock.
  const metrics = useMemo(() => doc?.metrics ?? [], [doc]);
  const boundIndices = useMemo(
    () => metrics.map((m, i) => (m.binding ? i : -1)).filter((i) => i >= 0),
    [metrics],
  );
  const bindings = useMemo(
    () => boundIndices.map((i) => metrics[i].binding),
    [boundIndices, metrics],
  );
  const { results } = useBindings(bindings);
  const resolved = useMemo(() => {
    const out = new Array(metrics.length).fill(undefined);
    if (results) boundIndices.forEach((mi, bi) => (out[mi] = results[bi]));
    return out;
  }, [metrics.length, boundIndices, results]);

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
        <MetricGridBlock block={{ kind: 'metric_grid', items: metrics }} resolved={resolved} />
      )}

      <MarkdownBlock block={{ kind: 'markdown', content: doc.body || '' }} />
    </div>
  );
}

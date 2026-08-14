import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { API_BASE } from '../config';
import MarkdownBlock from './blocks/MarkdownBlock';
import MetricGridBlock from './blocks/MetricGridBlock';
import ExecArtifact from './canvas/blocks/artifacts/ExecArtifact';
import useBindings from '../hooks/useBindings';
import { collectBlockBindings, alignResolved } from './blocks/viewBindings';
import { STATE_CHANGED_EVENT } from '../stores/chatStore';
import useFilesStore from '../stores/filesStore';
import { findSymbolNote } from '../lib/symbolNotes';

// Conviction → badge styling (semantic tokens only).
const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success',
  medium: 'bg-primary/15 text-primary',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

// Notes change rarely relative to tab clicks — cache the full note per slug for
// the session. `null` marks a confirmed absence (no note yet for the symbol).
const docCache = new Map();

// #224: research folded into unified notes ("views"). A research note is a view
// whose subjects carry the symbol; we map symbol→slug via the views summary
// list, GET the full note by slug, and render view.blocks (markdown +
// metric_grid) plus top-level artifacts. The symbol comes from `subjects`, never
// from the slug (slug→symbol is one-way — BRK.B → brk-b).
export default function ResearchPanel({ symbol }) {
  const views = useFilesStore((s) => s.views);
  const loadKind = useFilesStore((s) => s.loadKind);
  const note = findSymbolNote(views, symbol);
  const slug = note?.slug ?? null;

  const cached = slug ? docCache.get(slug) : undefined;
  const [doc, setDoc] = useState(cached !== undefined ? cached : undefined);
  const [error, setError] = useState(null);
  // Monotonic request token so a stale in-flight fetch (after a symbol switch
  // or a forced refresh) can't overwrite a newer one.
  const reqIdRef = useRef(0);

  // We need the views list to resolve symbol→slug; ensure it's loaded.
  useEffect(() => {
    loadKind('views');
  }, [loadKind]);

  const loadDoc = useCallback(
    async (force) => {
      // No note for this symbol (theme-only or genuinely absent) → empty state.
      if (!slug) {
        setDoc(null);
        return;
      }
      if (!force && docCache.has(slug)) {
        setDoc(docCache.get(slug));
        return;
      }
      const myReq = ++reqIdRef.current;
      if (!force) setDoc(undefined); // forced refresh keeps the old doc visible
      setError(null);
      try {
        const res = await fetch(
          `${API_BASE}/api/files/views/${encodeURIComponent(slug)}`,
          { credentials: 'include' },
        );
        if (reqIdRef.current !== myReq) return;
        if (res.status === 404) {
          docCache.set(slug, null);
          setDoc(null);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (reqIdRef.current !== myReq) return;
        docCache.set(slug, data);
        setDoc(data);
      } catch (err) {
        if (reqIdRef.current === myReq) setError(err.message);
      }
    },
    [slug],
  );

  // Initial / symbol-change load, cache-first.
  useEffect(() => {
    loadDoc(false);
  }, [loadDoc]);

  // The session docCache would otherwise serve a stale note for the rest of the
  // session after the agent rewrites a note via a confirmed action. Subscribe to
  // the refresh bus, evict this note's entry, and refetch. Unified notes live in
  // the `views` kind now, so evict on `views` (GH #24).
  useEffect(() => {
    const onStateChanged = (e) => {
      const resources = e?.detail?.resources;
      if (!Array.isArray(resources) || resources.includes('views')) {
        if (slug) docCache.delete(slug);
        loadDoc(true);
      }
    };
    window.addEventListener(STATE_CHANGED_EVENT, onStateChanged);
    return () => window.removeEventListener(STATE_CHANGED_EVENT, onStateChanged);
  }, [slug, loadDoc]);

  // Resolve every live binding across the note's blocks (metric_grid items,
  // etc.) through the shared view-binding collector, aligned back per block.
  const blocks = useMemo(() => doc?.blocks ?? [], [doc]);
  const { bindings, slots } = useMemo(
    () => collectBlockBindings(blocks),
    [blocks],
  );
  const { results } = useBindings(bindings);
  const resolved = useMemo(
    () => alignResolved(blocks, slots, results),
    [blocks, slots, results],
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
        {(doc.title || doc.name) && (
          <span className="text-sm font-semibold text-foreground">
            {doc.title || doc.name}
          </span>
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

      {/* Blocks in document order. markdown + metric_grid are rendered directly
          (the item schema ResearchPanel has always rendered); any other kind
          degrades to nothing here — full-fidelity view rendering lives in the
          /views browser. */}
      {blocks.map((block, i) => {
        if (block.kind === 'metric_grid') {
          return <MetricGridBlock key={i} block={block} resolved={resolved[i]} />;
        }
        if (block.kind === 'markdown') {
          return <MarkdownBlock key={i} block={block} />;
        }
        return null;
      })}

      {/* Pinned artifacts from an execute_python run (charts / tables), served
          from durable storage so they persist with the note (issue #92). */}
      {(doc.artifacts ?? []).map((artifact, i) => (
        <ExecArtifact key={`${artifact.name}-${i}`} artifact={artifact} />
      ))}
    </div>
  );
}

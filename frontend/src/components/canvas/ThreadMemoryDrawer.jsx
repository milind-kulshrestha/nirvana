import { useEffect, useState, useCallback } from 'react';
import { Brain, Trash2, X } from 'lucide-react';
import useLayoutStore from '../../stores/layoutStore';
import useChatStore from '../../stores/chatStore';
import { API_BASE } from '../../config';

function Section({ title, count, children }) {
  return (
    <section className="border-b border-border last:border-b-0">
      <div className="flex items-center gap-2 px-4 py-2 bg-muted/30">
        <span className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
          {title}
        </span>
        {count != null && (
          <span className="text-[10px] text-muted-foreground/60 tabular-nums">
            {count}
          </span>
        )}
      </div>
      <div className="px-4 py-3">{children}</div>
    </section>
  );
}

function formatJSON(value) {
  if (value == null) return null;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export default function ThreadMemoryDrawer() {
  const open = useLayoutStore((s) => s.memoryDrawerOpen);
  const close = useLayoutStore((s) => s.closeMemoryDrawer);
  const conversationId = useChatStore((s) => s.currentConversationId);

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchMemory = useCallback(async () => {
    if (!conversationId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/memory/conversations/${conversationId}`,
        { credentials: 'include' },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setData(await res.json());
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [conversationId]);

  useEffect(() => {
    if (open && conversationId) fetchMemory();
  }, [open, conversationId, fetchMemory]);

  useEffect(() => {
    if (!open) return;
    const handler = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [open, close]);

  const clearSessionMemory = async () => {
    if (!conversationId) return;
    if (!window.confirm('Clear this thread\'s session memory? The agent will rebuild it from scratch.')) return;
    try {
      const res = await fetch(
        `${API_BASE}/api/memory/conversations/${conversationId}/session-memory`,
        { method: 'DELETE', credentials: 'include' },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await fetchMemory();
    } catch (e) {
      setError(e.message);
    }
  };

  const deleteFact = async (factId) => {
    try {
      const res = await fetch(
        `${API_BASE}/api/memory/facts/${factId}`,
        { method: 'DELETE', credentials: 'include' },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await fetchMemory();
    } catch (e) {
      setError(e.message);
    }
  };

  if (!open) return null;

  const sessionJSON = formatJSON(data?.session_memory);
  const facts = data?.facts ?? [];

  return (
    <>
      <div
        className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[2px]"
        onClick={close}
      />
      <aside
        className="fixed right-0 top-0 z-50 h-full w-[360px] bg-card border-l border-border shadow-xl flex flex-col"
        role="dialog"
        aria-label="Thread memory"
      >
        <header className="flex items-center justify-between h-12 px-4 border-b border-border shrink-0">
          <div className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-primary" strokeWidth={1.75} />
            <span className="text-sm font-semibold text-foreground">Thread memory</span>
          </div>
          <button
            onClick={close}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
            title="Close (Esc)"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto">
          {loading && (
            <div className="p-4 text-xs text-muted-foreground italic">Loading…</div>
          )}
          {error && (
            <div className="p-4 text-xs text-destructive">Error: {error}</div>
          )}

          {!loading && !error && (
            <>
              <Section title="Session memory">
                {sessionJSON ? (
                  <>
                    <pre className="text-xs font-mono text-foreground bg-muted/40 rounded-md p-3 overflow-x-auto whitespace-pre-wrap break-words">
                      {sessionJSON}
                    </pre>
                    <button
                      onClick={clearSessionMemory}
                      className="mt-3 inline-flex items-center gap-1.5 text-xs text-destructive hover:underline"
                    >
                      <Trash2 className="h-3 w-3" />
                      Clear session memory
                    </button>
                  </>
                ) : (
                  <p className="text-xs italic text-muted-foreground/60">
                    No session memory yet. The agent populates this as the thread evolves.
                  </p>
                )}
              </Section>

              <Section title="Facts" count={facts.length}>
                {facts.length === 0 ? (
                  <p className="text-xs italic text-muted-foreground/60">
                    No facts saved for this thread yet.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {facts.map((f) => (
                      <li
                        key={f.id}
                        className="group flex items-start gap-2 p-2 rounded-md border border-border bg-background"
                      >
                        <div className="flex-1 min-w-0">
                          <div className="text-[10px] uppercase tracking-wider text-muted-foreground/60">
                            {f.fact_type}
                          </div>
                          <div className="text-sm text-foreground break-words">
                            {f.content}
                          </div>
                        </div>
                        <button
                          onClick={() => deleteFact(f.id)}
                          className="opacity-0 group-hover:opacity-100 p-1 rounded text-muted-foreground hover:text-destructive transition-opacity"
                          title="Delete fact"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </Section>
            </>
          )}
        </div>
      </aside>
    </>
  );
}

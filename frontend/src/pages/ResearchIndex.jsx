import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, ArrowUpRight, Search, X } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import { noteSymbol } from '../lib/symbolNotes';
import PageHeader from '../components/PageHeader';

const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success ring-1 ring-inset ring-success/25',
  medium: 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/25',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

const CONVICTION_FILTERS = ['all', 'high', 'medium', 'low'];

export default function ResearchIndex() {
  const views = useFilesStore((s) => s.views);
  const loadKind = useFilesStore((s) => s.loadKind);
  const [query, setQuery] = useState('');
  const [conviction, setConviction] = useState('all');

  useEffect(() => {
    loadKind('views');
  }, [loadKind]);

  const docs = useMemo(
    () =>
      views
        .map((v) => ({ view: v, symbol: noteSymbol(v) }))
        .filter((d) => d.symbol),
    [views],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return docs.filter(({ view, symbol }) => {
      if (conviction !== 'all' && (view.conviction || 'none').toLowerCase() !== conviction) {
        return false;
      }
      if (!q) return true;
      return (
        symbol.toLowerCase().includes(q)
        || (view.title || '').toLowerCase().includes(q)
        || (view.name || '').toLowerCase().includes(q)
        || (view.slug || '').toLowerCase().includes(q)
      );
    });
  }, [docs, query, conviction]);

  if (docs.length === 0) {
    return (
      <div className="flex h-full items-center justify-center p-6 obsidian-grid-bg">
        <div className="surface-card rounded-2xl p-10 max-w-md text-center">
          <div className="mx-auto mb-4 h-12 w-12 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center">
            <BookOpen className="h-5 w-5 text-primary" strokeWidth={1.75} />
          </div>
          <p className="text-sm font-semibold text-foreground">No research yet</p>
          <p className="mt-1.5 text-xs text-muted-foreground leading-relaxed">
            Ask the agent to research a symbol, or create one under Library → Research.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto obsidian-grid-bg">
      <div className="mx-auto max-w-4xl px-5 py-5 space-y-4">
        <PageHeader
          title="Research"
          subtitle={`${docs.length} thesis brief${docs.length !== 1 ? 's' : ''} indexed by symbol`}
        />

        {/* Obsidian filter toolbar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
          <div className="relative flex-1 max-w-xs">
            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter ticker or thesis…"
              className="w-full h-8 pl-8 pr-7 rounded-lg bg-card border border-border/80 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                aria-label="Clear filter"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-1 bg-secondary/70 p-0.5 rounded-lg border border-border/70 self-start">
            {CONVICTION_FILTERS.map((level) => (
              <button
                key={level}
                type="button"
                onClick={() => setConviction(level)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-mono uppercase tracking-wide transition-colors ${
                  conviction === level
                    ? 'bg-card text-primary font-semibold shadow-sm ring-1 ring-inset ring-primary/25'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {level}
              </button>
            ))}
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="surface-card rounded-xl px-5 py-8 text-center text-xs text-muted-foreground">
            No research briefs match your filter.
          </div>
        ) : (
          <ul className="space-y-2">
            {filtered.map(({ view, symbol }) => (
              <li key={view.slug}>
                <Link
                  to={`/research/${view.slug}`}
                  className="surface-card group flex items-center gap-3.5 rounded-xl px-4 py-3.5 transition-all hover:border-primary/40 hover:bg-accent/55"
                >
                  <span className="font-mono text-xs font-bold text-primary px-2 py-0.5 rounded-md bg-primary/10 ring-1 ring-inset ring-primary/25">
                    {symbol}
                  </span>
                  <span className="flex-1 truncate text-[13.5px] font-medium text-foreground group-hover:text-primary transition-colors">
                    {view.title || view.name || view.slug}
                  </span>
                  {view.conviction && (
                    <span
                      className={`rounded-md px-2 py-0.5 text-[10px] font-mono font-semibold uppercase tracking-wider ${
                        CONVICTION_STYLES[view.conviction] || CONVICTION_STYLES.none
                      }`}
                    >
                      {view.conviction}
                    </span>
                  )}
                  <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground/40 group-hover:text-primary transition-colors shrink-0" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

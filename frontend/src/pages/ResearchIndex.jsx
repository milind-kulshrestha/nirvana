import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import { noteSymbol } from '../lib/symbolNotes';

// Conviction → badge styling (semantic tokens only); mirrors ResearchPanel.
const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success',
  medium: 'bg-primary/15 text-primary',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

// Standalone discovery for research notes. #224: research folded into unified
// notes ("views"), so this reads the `views` kind and filters to *symbol notes*
// — a view whose subjects carry a ticker-shaped string. The symbol is derived
// from `subjects`, never from the slug. Order follows list_views (no new sort).
export default function ResearchIndex() {
  const views = useFilesStore((s) => s.views);
  const loadKind = useFilesStore((s) => s.loadKind);

  useEffect(() => {
    loadKind('views');
  }, [loadKind]);

  const docs = views
    .map((v) => ({ view: v, symbol: noteSymbol(v) }))
    .filter((d) => d.symbol);

  if (docs.length === 0) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div className="max-w-sm text-center text-sm text-muted-foreground">
          <BookOpen
            className="mx-auto mb-3 h-8 w-8 text-muted-foreground/50"
            strokeWidth={1.5}
          />
          <p className="font-medium text-foreground">No research yet</p>
          <p className="mt-1">
            Ask the agent to research a symbol, or create one under Library →
            Research.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto bg-background">
      <div className="mx-auto max-w-3xl px-6 py-6">
        <h1 className="mb-4 text-lg font-semibold text-foreground">Research</h1>
        <ul className="space-y-2">
          {docs.map(({ view, symbol }) => (
            <li key={view.slug}>
              <Link
                to={`/research/${view.slug}`}
                className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3 transition-colors hover:bg-muted/60"
              >
                <span className="font-mono text-sm font-semibold text-foreground">
                  {symbol}
                </span>
                <span className="flex-1 truncate text-sm text-muted-foreground">
                  {view.title || view.name || view.slug}
                </span>
                {view.conviction && (
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                      CONVICTION_STYLES[view.conviction] || CONVICTION_STYLES.none
                    }`}
                  >
                    {view.conviction}
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

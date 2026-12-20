import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, ArrowUpRight } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import { noteSymbol } from '../lib/symbolNotes';
import PageHeader from '../components/PageHeader';

const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success ring-1 ring-inset ring-success/25',
  medium: 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/25',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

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
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-5 py-5">
        <PageHeader
          title="Research"
          subtitle={`${docs.length} thesis brief${docs.length !== 1 ? 's' : ''} indexed by symbol`}
        />
        <ul className="space-y-2">
          {docs.map(({ view, symbol }) => (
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
      </div>
    </div>
  );
}

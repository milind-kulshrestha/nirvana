import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen } from 'lucide-react';
import useFilesStore from '../stores/filesStore';

// Conviction → badge styling (semantic tokens only); mirrors ResearchPanel.
const CONVICTION_STYLES = {
  high: 'bg-success/15 text-success',
  medium: 'bg-primary/15 text-primary',
  low: 'bg-muted text-muted-foreground',
  none: 'bg-muted text-muted-foreground',
};

// Standalone discovery for research docs: a list/index (not tabs — research
// scales to one doc per researched ticker), each row opening /research/<slug>.
export default function ResearchIndex() {
  const docs = useFilesStore((s) => s.research);
  const loadKind = useFilesStore((s) => s.loadKind);

  useEffect(() => {
    loadKind('research');
  }, [loadKind]);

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
          {docs.map((d) => (
            <li key={d.slug}>
              <Link
                to={`/research/${d.slug}`}
                className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3 transition-colors hover:bg-muted/60"
              >
                <span className="font-mono text-sm font-semibold text-foreground">
                  {d.symbol}
                </span>
                <span className="flex-1 truncate text-sm text-muted-foreground">
                  {d.name || d.slug}
                </span>
                {d.conviction && (
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                      CONVICTION_STYLES[d.conviction] || CONVICTION_STYLES.none
                    }`}
                  >
                    {d.conviction}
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

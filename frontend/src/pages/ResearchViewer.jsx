import { useEffect } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Loader2, Pencil } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import ResearchPanel from '../components/ResearchPanel';

// Read-only viewer for a single research doc. ResearchPanel renders by `symbol`,
// and the slug→symbol map is one-way (BRK.B → brk-b), so resolve the symbol from
// the loaded research summary list rather than inverting the slug.
export default function ResearchViewer() {
  const { slug } = useParams();
  const docs = useFilesStore((s) => s.research);
  const loadKind = useFilesStore((s) => s.loadKind);

  useEffect(() => {
    loadKind('research');
  }, [loadKind]);

  const doc = docs.find((d) => d.slug === slug);

  if (!doc) {
    // Empty list = still loading (show spinner); a populated list without this
    // slug = genuinely absent (say so).
    if (docs.length === 0) {
      return (
        <div className="flex h-full items-center justify-center text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
        </div>
      );
    }
    return (
      <div className="p-6 text-sm text-muted-foreground italic">
        No research named “{slug}” — ask the agent to build one, or create it in
        the file browser.
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto bg-background">
      <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-lg font-semibold text-foreground">
              {doc.name || doc.symbol}
            </h1>
            <p className="font-mono text-sm text-muted-foreground">{doc.symbol}</p>
          </div>
          <Link
            to={`/files/research/${slug}`}
            className="flex shrink-0 items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium text-foreground transition-colors hover:bg-muted"
            title="Edit the research JSON"
          >
            <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
            Edit
          </Link>
        </div>
        <ResearchPanel symbol={doc.symbol} />
      </div>
    </div>
  );
}

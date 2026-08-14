import { useEffect } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Loader2, Pencil } from 'lucide-react';
import useFilesStore from '../stores/filesStore';
import ResearchPanel from '../components/ResearchPanel';
import { noteSymbol } from '../lib/symbolNotes';

// Read-only viewer for a single research note. #224: research folded into
// unified notes ("views"), so we resolve the note from the `views` list (which
// dual-reads legacy research/*.md, so migrated and not-yet-migrated notes both
// appear). ResearchPanel renders by `symbol`, derived from the note's subjects
// (slug→symbol is one-way — BRK.B → brk-b), so we hand it the subject, not the
// slug.
export default function ResearchViewer() {
  const { slug } = useParams();
  const views = useFilesStore((s) => s.views);
  const research = useFilesStore((s) => s.research);
  const loadKind = useFilesStore((s) => s.loadKind);

  useEffect(() => {
    // views resolves the note; research tells us whether a same-slug note is
    // still legacy (not yet migrated), which decides the Edit target.
    loadKind('views');
    loadKind('research');
  }, [loadKind]);

  const view = views.find((v) => v.slug === slug);
  const symbol = noteSymbol(view);

  if (!view) {
    // Empty list = still loading (show spinner); a populated list without this
    // slug = genuinely absent (say so).
    if (views.length === 0) {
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

  // Edit target: a note still on disk as legacy research/<slug>.md edits there;
  // a migrated (or agent-authored) note edits as a views/<slug>.json. Editing a
  // legacy note through the views editor would 404 (no .json yet).
  const isLegacy = research.some((r) => r.slug === slug);
  const editKind = isLegacy ? 'research' : 'views';

  return (
    <div className="h-full overflow-y-auto bg-background">
      <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-lg font-semibold text-foreground">
              {view.title || view.name || symbol}
            </h1>
            {symbol && (
              <p className="font-mono text-sm text-muted-foreground">{symbol}</p>
            )}
          </div>
          <Link
            to={`/files/${editKind}/${slug}`}
            className="flex shrink-0 items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium text-foreground transition-colors hover:bg-muted"
            title="Edit the note source"
          >
            <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
            Edit
          </Link>
        </div>
        <ResearchPanel symbol={symbol} />
      </div>
    </div>
  );
}

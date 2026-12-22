import { useEffect } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Loader2, Pencil } from 'lucide-react';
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
    <div className="h-full overflow-y-auto bg-background obsidian-grid-bg">
      <div className="glass-bar sticky top-0 z-10 border-b border-border/80 px-6 py-3">
        <div className="mx-auto max-w-4xl flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              to="/research"
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium text-muted-foreground hover:text-foreground hover:bg-accent/70 transition-colors shrink-0"
              title="All Research"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Research</span>
            </Link>
            {symbol && (
              <span className="font-mono text-xs font-bold text-primary px-2 py-0.5 rounded-md bg-primary/15 ring-1 ring-inset ring-primary/30 shrink-0">
                {symbol}
              </span>
            )}
            <h1 className="truncate text-[15px] font-bold tracking-[-0.015em] text-foreground">
              {view.title || view.name || symbol}
            </h1>
          </div>
          <Link
            to={`/files/${editKind}/${slug}`}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-secondary/80 border border-border/80 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-accent hover:border-primary/40 active:scale-[0.98]"
            title="Edit the note source"
          >
            <Pencil className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={2} />
            Edit
          </Link>
        </div>
      </div>

      <div className="mx-auto max-w-4xl space-y-4 px-6 py-6">
        <div className="surface-card rounded-2xl p-6">
          <ResearchPanel symbol={symbol} />
        </div>
      </div>
    </div>
  );
}

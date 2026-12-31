import { useEffect, useState } from 'react';
import { AlertTriangle, FileCode, Loader2, ShieldAlert } from 'lucide-react';
import useFilesStore from '../../stores/filesStore';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/dialog';
import { Button } from '../ui/button';

export default function DeleteImpactDialog({
  open,
  kind,
  slug,
  onConfirm,
  onClose,
}) {
  const fetchDeleteImpact = useFilesStore((s) => s.fetchDeleteImpact);
  const [impact, setImpact] = useState(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open || !kind || !slug) {
      setImpact(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchDeleteImpact(kind, slug)
      .then((data) => {
        if (!cancelled) setImpact(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, kind, slug, fetchDeleteImpact]);

  const handleConfirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      onClose();
    } catch (err) {
      setError(err?.message || 'Delete failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-lg max-h-[82vh] flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-destructive">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>
              Delete {kind}/{slug}?
            </span>
          </DialogTitle>
          <DialogDescription>
            This permanently deletes the files from disk and removes all
            associated tool calls, agent references, and harness wiring.
          </DialogDescription>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto space-y-3 py-1 text-xs">
          {loading && (
            <div className="flex items-center gap-2 py-4 text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Scanning harness and workspace references…</span>
            </div>
          )}

          {!loading && impact && (
            <>
              {impact.harness_effects?.length > 0 && (
                <div className="rounded-lg border border-destructive/25 bg-destructive/5 p-3 space-y-1.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-destructive">
                    <ShieldAlert className="h-3.5 w-3.5" />
                    Harness & Tool Cleanup
                  </div>
                  <ul className="list-disc pl-4 space-y-1 text-foreground/90">
                    {impact.harness_effects.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </div>
              )}

              {impact.files?.length > 0 && (
                <div className="rounded-lg border border-border bg-muted/40 p-3 space-y-1.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    <FileCode className="h-3.5 w-3.5" />
                    Files Removed ({impact.files.length})
                  </div>
                  <div className="font-mono text-[11px] space-y-0.5 text-muted-foreground max-h-28 overflow-y-auto">
                    {impact.files.map((f) => (
                      <div key={f} className="truncate">
                        ~/.nirvana/{f}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(impact.referencing_agents?.length > 0 ||
                impact.referencing_views?.length > 0 ||
                impact.referencing_conversations > 0 ||
                impact.permission_rules?.length > 0 ||
                impact.pending_actions > 0) && (
                <div className="rounded-lg border border-border p-3 space-y-1 text-muted-foreground">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-foreground">
                    References to be stripped
                  </div>
                  {impact.referencing_agents?.length > 0 && (
                    <div>
                      Agents:{' '}
                      <span className="font-mono text-foreground">
                        {impact.referencing_agents.map((a) => a.slug).join(', ')}
                      </span>
                    </div>
                  )}
                  {impact.referencing_views?.length > 0 && (
                    <div>
                      View workflows:{' '}
                      <span className="font-mono text-foreground">
                        {impact.referencing_views.map((v) => v.slug).join(', ')}
                      </span>
                    </div>
                  )}
                  {impact.referencing_conversations > 0 && (
                    <div>
                      Conversations:{' '}
                      <span className="font-mono text-foreground">
                        {impact.referencing_conversations}
                      </span>
                    </div>
                  )}
                  {impact.permission_rules?.length > 0 && (
                    <div>
                      Permission rules:{' '}
                      <span className="font-mono text-foreground">
                        {impact.permission_rules.map((r) => `${r.bucket}:${r.pattern}`).join(', ')}
                      </span>
                    </div>
                  )}
                  {impact.pending_actions > 0 && (
                    <div>
                      Pending tool actions to cancel:{' '}
                      <span className="font-mono text-foreground">
                        {impact.pending_actions}
                      </span>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {error && <p className="text-xs text-destructive">{error}</p>}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={handleConfirm}
            disabled={busy}
          >
            {busy ? (
              <>
                <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                Deleting…
              </>
            ) : (
              'Delete & Clean Up'
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

import { useEffect, useState } from 'react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/dialog';

/**
 * Single dialog for slug-prompt operations (New / Rename / Duplicate).
 *
 * Backend validation is authoritative — we surface its error message instead
 * of duplicating slug rules here.
 */
export default function SlugDialog({
  open,
  title,
  description,
  initialSlug = '',
  submitLabel = 'Create',
  onSubmit,
  onClose,
}) {
  const [slug, setSlug] = useState(initialSlug);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Reset local state every time the dialog opens.
  useEffect(() => {
    if (open) {
      setSlug(initialSlug);
      setError(null);
      setBusy(false);
    }
  }, [open, initialSlug]);

  const submit = async (e) => {
    e?.preventDefault?.();
    const trimmed = slug.trim();
    if (!trimmed) {
      setError('Slug is required.');
      return;
    }
    if (trimmed === initialSlug) {
      onClose();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(trimmed);
      onClose();
    } catch (err) {
      setError(err.message || 'Something went wrong.');
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1.5">
            <label htmlFor="slug" className="text-xs font-medium text-muted-foreground">
              Slug
            </label>
            <input
              id="slug"
              autoFocus
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              placeholder="lowercase-with-hyphens"
              className="w-full px-3 py-2 rounded-md border border-border bg-background text-sm
                focus:outline-none focus:ring-2 focus:ring-ring"
              disabled={busy}
            />
            {error && (
              <p className="text-xs text-destructive">{error}</p>
            )}
          </div>
          <DialogFooter>
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="px-3 py-1.5 rounded-md text-sm text-muted-foreground hover:bg-muted transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="px-3 py-1.5 rounded-md text-sm font-medium
                bg-primary text-primary-foreground hover:bg-primary/90
                disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              {busy ? 'Working…' : submitLabel}
            </button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

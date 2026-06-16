// Shared loading / error presentation for blocks whose single data slot is a
// live binding. Returns null when the envelope is ready to render.
export function bindingState(block, envelope) {
  if (!block?.binding) return null; // static block — nothing to wait on
  if (envelope === undefined) {
    return <div className="h-24 rounded-md bg-muted animate-pulse" />;
  }
  if (envelope?.meta?.error) {
    return (
      <div
        className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground italic"
        title={envelope.meta.error}
      >
        Data unavailable: {envelope.meta.error}
      </div>
    );
  }
  return null;
}

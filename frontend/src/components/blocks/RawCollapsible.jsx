import { useState } from 'react';

// Collapsible raw-JSON / raw-text fallback shared by the view block renderer and
// the canvas artifact renderer (GH #26): malformed or unrenderable agent output
// stays inspectable, never invisible, and degrades identically across both
// substrates. Strings render verbatim; everything else is pretty-printed JSON.
export default function RawCollapsible({ value, label = 'raw output' }) {
  const [open, setOpen] = useState(false);
  const text =
    typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  return (
    <div className="rounded-md border border-border bg-muted/40">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full text-left px-3 py-1.5 text-[11px] font-mono text-muted-foreground hover:text-foreground transition-colors"
      >
        {open ? '▾' : '▸'} {label}
      </button>
      {open && (
        <pre className="px-3 pb-2 text-[11px] font-mono text-muted-foreground whitespace-pre-wrap break-all max-h-80 overflow-auto">
          {text}
        </pre>
      )}
    </div>
  );
}

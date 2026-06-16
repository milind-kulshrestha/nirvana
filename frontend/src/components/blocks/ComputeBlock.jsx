import { FlaskConical } from 'lucide-react';

// `compute` is reserved in the block vocabulary: validated on save, never
// resolved or executed. Render an inert placeholder so saved views that
// include one degrade visibly instead of mysteriously.
export default function ComputeBlock({ block }) {
  return (
    <div className="rounded-md border border-dashed border-border bg-muted/30 px-3 py-2.5 flex items-center gap-2">
      <FlaskConical
        className="h-4 w-4 text-muted-foreground shrink-0"
        strokeWidth={1.75}
      />
      <div className="text-xs text-muted-foreground">
        <span className="font-medium">Compute block</span> — reserved, not
        executed yet{block?.label ? `: ${block.label}` : ''}
      </div>
    </div>
  );
}

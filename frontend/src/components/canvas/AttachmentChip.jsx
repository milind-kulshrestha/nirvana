import { useState } from 'react';
import { Paperclip, ChevronDown, ChevronRight } from 'lucide-react';

/**
 * Renders a "Send to AI" payload (the snapshot a dashboard pushed into a
 * user message) as a compact, expandable chip. Stays out of the way until
 * the user wants to inspect what the agent actually saw.
 *
 * The chip is rendered inside the user MessageBlock; the agent receives
 * the same payload via the message metadata pipeline.
 */
export default function AttachmentChip({ context }) {
  const [open, setOpen] = useState(false);
  if (!context) return null;

  const { type, label, symbol, summary } = labelize(context);
  const Chevron = open ? ChevronDown : ChevronRight;

  return (
    <div className="mt-2 rounded-md border border-border/60 bg-muted/30 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center gap-2 px-2.5 py-1.5 text-xs text-muted-foreground hover:bg-muted/50 transition-colors duration-fast"
      >
        <Paperclip className="h-3 w-3" strokeWidth={1.75} />
        <span className="font-medium text-foreground/80">{type}</span>
        {(symbol || label) && (
          <span className="text-muted-foreground">· {symbol || label}</span>
        )}
        {summary && (
          <span className="text-muted-foreground/70 truncate flex-1 text-left">
            — {summary}
          </span>
        )}
        <Chevron className="h-3 w-3 ml-auto flex-shrink-0" strokeWidth={2} />
      </button>
      {open && (
        <pre className="px-2.5 py-2 text-[11px] font-mono text-muted-foreground bg-background/50 overflow-x-auto max-h-64 border-t border-border/60">
          {JSON.stringify(context, null, 2)}
        </pre>
      )}
    </div>
  );
}

/**
 * Pull a human-readable label out of the snapshot. Falls back gracefully —
 * any registered serializer will surface *something*, but the schemas in
 * `useAISerializable` registrations vary by component, so we duck-type.
 */
function labelize(ctx) {
  const type = ctx.type
    || (ctx.symbol ? 'Stock' : ctx.watchlist_name ? 'Watchlist' : 'Snapshot');
  const symbol = ctx.symbol || null;
  const label = ctx.watchlist_name || ctx.label || ctx.name || null;
  // A one-line "what's in here" preview — pick whichever common field exists.
  const summary =
    ctx.price != null ? `$${formatNumber(ctx.price)}`
    : ctx.item_count != null ? `${ctx.item_count} items`
    : ctx.symbols?.length ? `${ctx.symbols.length} symbols`
    : null;
  return { type, label, symbol, summary };
}

const formatNumber = (n) => {
  if (typeof n !== 'number' || !isFinite(n)) return String(n);
  return n >= 1000 ? n.toLocaleString(undefined, { maximumFractionDigits: 2 }) : n.toFixed(2);
};

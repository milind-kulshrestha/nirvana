import { Component, useState } from 'react';
import blockRegistry from './blockRegistry';

// Collapsible raw-JSON fallback for blocks that can't render: unknown kinds
// and render-time throws. Mirrors the canvas artifact fallback so malformed
// agent output is inspectable, never invisible.
function RawBlock({ block, label = 'raw block' }) {
  const [open, setOpen] = useState(false);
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
          {JSON.stringify(block, null, 2)}
        </pre>
      )}
    </div>
  );
}

// Catches render-time throws in a block component and degrades to the raw
// fallback, so one malformed block can never take down the whole view.
class BlockBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return <RawBlock block={this.props.block} label="block failed to render" />;
    }
    return this.props.children;
  }
}

// `block` is one entry from a view's blocks[]; `resolved` carries the block's
// resolved binding envelopes — a single envelope for one-slot blocks
// (table/chart/quote_card), an items-aligned array for metric_grid.
export default function BlockRenderer({ block, resolved }) {
  const Renderer = block?.kind ? blockRegistry[block.kind] : null;
  if (!Renderer) {
    return (
      <RawBlock
        block={block}
        label={`unknown block kind ${JSON.stringify(block?.kind ?? null)}`}
      />
    );
  }
  return (
    <BlockBoundary block={block}>
      <Renderer block={block} resolved={resolved} />
    </BlockBoundary>
  );
}

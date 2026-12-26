import { Suspense } from 'react';
import blockRegistry from './blockRegistry';
import RawCollapsible from './RawCollapsible';
import ErrorBoundary from './ErrorBoundary';

// `block` is one entry from a view's blocks[]; `resolved` carries the block's
// resolved binding envelopes — a single envelope for one-slot blocks
// (table/chart/quote_card), an items-aligned array for metric_grid. Unknown
// kinds and render-time throws degrade to the shared raw-JSON fallback so
// malformed agent output is inspectable, never invisible (GH #26).
export default function BlockRenderer({ block, resolved }) {
  const Renderer = block?.kind ? blockRegistry[block.kind] : null;
  if (!Renderer) {
    return (
      <RawCollapsible
        value={block}
        label={`unknown block kind ${JSON.stringify(block?.kind ?? null)}`}
      />
    );
  }
  return (
    <ErrorBoundary
      fallback={<RawCollapsible value={block} label="block failed to render" />}
    >
      <Suspense fallback={null}>
        <Renderer
          block={block}
          resolved={resolved}
          renderNested={(nestedBlock, nestedResolved) => (
            <BlockRenderer block={nestedBlock} resolved={nestedResolved} />
          )}
        />
      </Suspense>
    </ErrorBoundary>
  );
}

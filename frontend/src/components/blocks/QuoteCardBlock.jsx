import QuoteCardArtifact from '@/components/canvas/blocks/artifacts/QuoteCardArtifact';
import { bindingState } from './bindingStates';

// Quote cards are always bound (validated on save) — render the resolved
// quote envelope through the canvas QuoteCardArtifact.
export default function QuoteCardBlock({ block, resolved }) {
  const pending = bindingState(block, resolved);
  if (pending) return pending;
  return <QuoteCardArtifact data={resolved} />;
}

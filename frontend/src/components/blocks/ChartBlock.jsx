import ChartArtifact from '@/components/canvas/blocks/artifacts/ChartArtifact';
import { bindingState } from './bindingStates';

// Thin adapter over the canvas ChartArtifact: bound blocks pass the history
// envelope straight through; static blocks wrap their series in the
// { data: rows } shape its normalizer accepts.
export default function ChartBlock({ block, resolved }) {
  const pending = bindingState(block, resolved);
  if (pending) return pending;

  const data = block?.binding
    ? resolved
    : { data: block?.series ?? [], symbol: block?.title || '' };
  return <ChartArtifact data={data} />;
}

import TableArtifact from '@/components/canvas/blocks/artifacts/TableArtifact';
import { bindingState } from './bindingStates';

// Thin adapter over the canvas TableArtifact: static blocks carry the flat
// {columns, rows} shape its normalizer already accepts; bound blocks hand it
// the resolved market-data envelope.
export default function TableBlock({ block, resolved }) {
  const pending = bindingState(block, resolved);
  if (pending) return pending;

  const data = block?.binding
    ? resolved
    : { columns: block?.columns ?? [], rows: block?.rows ?? [] };
  return <TableArtifact data={data} />;
}

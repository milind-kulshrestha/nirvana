// Maps a tool result's `render_hint` to the component that renders it.
//
// This is the single extension point for typed agent-output rendering. New
// artifact kinds (the reserved `metric` type lands with the tracked-metric
// spine in P2/P3) register here — nothing else needs to change.
import TableArtifact from './TableArtifact';
import ChartArtifact from './ChartArtifact';
import QuoteCardArtifact from './QuoteCardArtifact';

export const artifactRegistry = {
  table: TableArtifact,
  chart: ChartArtifact,
  quote_card: QuoteCardArtifact,
  // metric: reserved — added when a metric-shaped tool / chart-spec exists.
};

export default artifactRegistry;

import TableArtifact from './TableArtifact';
import ChartArtifact from './ChartArtifact';
import QuoteCardArtifact from './QuoteCardArtifact';

// Single extension point for typed tool-result rendering (Epic #18).
// Maps a tool's `render_hint` to its presentational component. This is the seam
// the P2–P4 tracked-metric spine plugs into: `metric` is reserved in the
// vocabulary but has no renderer until the metric tool lands.
const artifactRegistry = {
  table: TableArtifact,
  chart: ChartArtifact,
  quote_card: QuoteCardArtifact,
  // metric: MetricArtifact,  // reserved — added with the P2/P3 metric spine
};

export default artifactRegistry;

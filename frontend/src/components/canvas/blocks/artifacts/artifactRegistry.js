import { lazy } from 'react';
import TableArtifact from './TableArtifact';
import QuoteCardArtifact from './QuoteCardArtifact';

// ponytail: ChartArtifact pulls lightweight-charts (~176KB); lazy so it doesn't
// land in the initial bundle. ToolResultArtifact wraps renders in <Suspense>.
const ChartArtifact = lazy(() => import('./ChartArtifact'));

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

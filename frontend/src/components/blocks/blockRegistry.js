import MarkdownBlock from './MarkdownBlock';
import MetricGridBlock from './MetricGridBlock';
import TableBlock from './TableBlock';
import ChartBlock from './ChartBlock';
import QuoteCardBlock from './QuoteCardBlock';
import ComputeBlock from './ComputeBlock';

// Single extension point for view-block rendering — the artifact-substrate
// mirror of canvas/blocks/artifacts/artifactRegistry.js. Backend validation
// (app/lib/files/views.py BLOCK_KINDS) is the source of truth for what can be
// saved; anything that slips past renders the unknown-kind placeholder.
const blockRegistry = {
  markdown: MarkdownBlock,
  metric_grid: MetricGridBlock,
  table: TableBlock,
  chart: ChartBlock,
  quote_card: QuoteCardBlock,
  compute: ComputeBlock,
};

export default blockRegistry;

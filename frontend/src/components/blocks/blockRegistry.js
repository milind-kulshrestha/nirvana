import { lazy } from 'react';
import MetricGridBlock from './MetricGridBlock';
import TableBlock from './TableBlock';
import QuoteCardBlock from './QuoteCardBlock';
import ComputeBlock from './ComputeBlock';

// ponytail: MarkdownBlock pulls react-markdown+unified (~336KB); ChartBlock
// pulls lightweight-charts (~176KB) via ChartArtifact. Lazy so the initial
// bundle stays lean. BlockRenderer wraps renders in <Suspense>.
const MarkdownBlock = lazy(() => import('./MarkdownBlock'));
const ChartBlock = lazy(() => import('./ChartBlock'));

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

import { describe, it, expect, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

// CandlestickChart (pulled in transitively by ChartBlock → ChartArtifact)
// loads themeStore + lightweight-charts at module eval; stub it to keep this
// test focused on block routing and binding states.
vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

// blockRegistry uses React.lazy() for MarkdownBlock and ChartBlock; renderToStaticMarkup
// is synchronous so Suspense never resolves. Mock the registry with direct (non-lazy)
// imports so the routing tests stay synchronous.
vi.mock('./blockRegistry', async () => {
  const [
    { default: MarkdownBlock },
    { default: MetricGridBlock },
    { default: TableBlock },
    { default: ChartBlock },
    { default: QuoteCardBlock },
    { default: ComputeBlock },
  ] = await Promise.all([
    import('./MarkdownBlock'),
    import('./MetricGridBlock'),
    import('./TableBlock'),
    import('./ChartBlock'),
    import('./QuoteCardBlock'),
    import('./ComputeBlock'),
  ]);
  return {
    default: { markdown: MarkdownBlock, metric_grid: MetricGridBlock, table: TableBlock, chart: ChartBlock, quote_card: QuoteCardBlock, compute: ComputeBlock },
  };
});

import BlockRenderer from './BlockRenderer';

const render = (block, resolved) =>
  renderToStaticMarkup(<BlockRenderer block={block} resolved={resolved} />);

describe('BlockRenderer', () => {
  it('renders markdown content as prose', () => {
    const html = render({ kind: 'markdown', content: '## Margins matter' });
    expect(html).toContain('Margins matter');
    expect(html).toContain('<h2');
  });

  it('renders a static table through the table artifact', () => {
    const html = render({
      kind: 'table',
      columns: ['symbol', 'margin'],
      rows: [{ symbol: 'NVDA', margin: '74%' }],
    });
    expect(html).toContain('<table');
    expect(html).toContain('NVDA');
  });

  it('renders a bound table from a resolved envelope', () => {
    const block = {
      kind: 'table',
      binding: { source: 'insider_trading', symbol: 'AAPL' },
    };
    const envelope = {
      data: [{ insider: 'Cook', shares: 1000 }],
      meta: { source: 'sec_edgar', is_stale: false },
    };
    const html = render(block, envelope);
    expect(html).toContain('<table');
    expect(html).toContain('Cook');
  });

  it('shows a loading skeleton while a binding is unresolved', () => {
    const block = { kind: 'quote_card', binding: { source: 'quote', symbol: 'NVDA' } };
    const html = render(block, undefined);
    expect(html).toContain('animate-pulse');
  });

  it('degrades a binding error envelope to a muted message', () => {
    const block = { kind: 'quote_card', binding: { source: 'quote', symbol: 'NVDA' } };
    const envelope = { data: null, meta: { error: 'provider down', is_stale: true } };
    const html = render(block, envelope);
    expect(html).toContain('Data unavailable');
    expect(html).toContain('provider down');
  });

  it('renders metric_grid with static values, trends, and binding states', () => {
    const block = {
      kind: 'metric_grid',
      items: [
        { label: 'Gross Margin', value: '46.6%', trend: 'up' },
        { label: 'P/E', binding: { source: 'fundamentals', symbol: 'AAPL', field: 'pe_ratio' } },
        { label: 'Bad', binding: { source: 'fundamentals', symbol: 'AAPL', field: 'nope' } },
      ],
    };
    const resolved = [
      undefined, // static slot — ignored
      { data: 31.2, meta: { field: 'pe_ratio' } },
      { data: null, meta: { error: "field 'nope' not present" } },
    ];
    const html = render(block, resolved);
    expect(html).toContain('Gross Margin');
    expect(html).toContain('46.6%');
    expect(html).toContain('31.2');
    expect(html).toContain('unavailable');
  });

  it('renders the inert compute placeholder', () => {
    const html = render({ kind: 'compute', label: 'RRS spread' });
    expect(html).toContain('Compute block');
    expect(html).toContain('RRS spread');
  });

  it('falls back to a raw block for unknown kinds (no throw)', () => {
    const html = render({ kind: 'hologram', anything: true });
    expect(html).toContain('unknown block kind');
    expect(html).toContain('hologram');
  });

  it('renders a chart from a resolved history envelope', () => {
    const block = { kind: 'chart', binding: { source: 'history', symbol: 'NVDA' } };
    const envelope = {
      data: { symbol: 'NVDA', data: [{ date: '2026-06-01', close: 120 }] },
      meta: { source: 'yfinance' },
    };
    const html = render(block, envelope);
    expect(html).toContain('data-chart="NVDA"');
  });
});

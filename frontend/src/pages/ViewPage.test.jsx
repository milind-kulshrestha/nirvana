import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

// blockRegistry uses React.lazy() for MarkdownBlock and ChartBlock; use
// synchronous imports here so act()-based rendering resolves without Suspense.
vi.mock('@/components/blocks/blockRegistry', async () => {
  const [
    { default: MarkdownBlock },
    { default: MetricGridBlock },
    { default: TableBlock },
    { default: ChartBlock },
    { default: QuoteCardBlock },
    { default: ComputeBlock },
  ] = await Promise.all([
    import('@/components/blocks/MarkdownBlock'),
    import('@/components/blocks/MetricGridBlock'),
    import('@/components/blocks/TableBlock'),
    import('@/components/blocks/ChartBlock'),
    import('@/components/blocks/QuoteCardBlock'),
    import('@/components/blocks/ComputeBlock'),
  ]);
  return {
    default: { markdown: MarkdownBlock, metric_grid: MetricGridBlock, table: TableBlock, chart: ChartBlock, quote_card: QuoteCardBlock, compute: ComputeBlock },
  };
});

import ViewPage from './ViewPage';
import {
  alignResolved,
  collectBlockBindings,
} from '../components/blocks/viewBindings';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const VIEW = {
  slug: 'semis',
  title: 'Semiconductor Margins',
  description: 'NVDA vs AMD',
  subjects: ['NVDA', 'AMD'],
  schema_version: 1,
  blocks: [
    { kind: 'markdown', content: '## Why margins matter' },
    {
      kind: 'metric_grid',
      items: [
        { label: 'Static', value: '74%' },
        { label: 'Bound', binding: { source: 'quote', symbol: 'NVDA', field: 'price' } },
      ],
    },
    { kind: 'quote_card', binding: { source: 'quote', symbol: 'AMD' } },
    { kind: 'compute', label: 'spread' },
  ],
};

describe('collectBlockBindings / alignResolved', () => {
  it('collects bindings depth-first with slot addressing', () => {
    const { bindings, slots } = collectBlockBindings(VIEW.blocks);
    expect(bindings).toEqual([
      { source: 'quote', symbol: 'NVDA', field: 'price' },
      { source: 'quote', symbol: 'AMD' },
    ]);
    expect(slots).toEqual([
      { blockIndex: 1, array: 'items', arrayIndex: 1 },
      { blockIndex: 2 },
    ]);
  });

  it('aligns envelopes back to per-block resolved props', () => {
    const { slots } = collectBlockBindings(VIEW.blocks);
    const results = [
      { data: 120, meta: {} },
      { data: { symbol: 'AMD', price: 160 }, meta: {} },
    ];
    const resolved = alignResolved(VIEW.blocks, slots, results);
    expect(resolved[0]).toBeUndefined(); // markdown — nothing bound
    expect(resolved[1]).toEqual([undefined, { data: 120, meta: {} }]);
    expect(resolved[2]).toEqual({ data: { symbol: 'AMD', price: 160 }, meta: {} });
    expect(resolved[3]).toBeUndefined(); // compute — never resolved
  });

  it('returns all-undefined while results are pending', () => {
    const { slots } = collectBlockBindings(VIEW.blocks);
    const resolved = alignResolved(VIEW.blocks, slots, null);
    expect(resolved).toEqual([undefined, undefined, undefined, undefined]);
  });
});

describe('ViewPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  async function mount(slug) {
    const container = document.createElement('div');
    const root = createRoot(container);
    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={[`/views/${slug}`]}>
          <Routes>
            <Route path="views/:slug" element={<ViewPage />} />
          </Routes>
        </MemoryRouter>,
      );
    });
    return { container, unmount: () => act(async () => root.unmount()) };
  }

  it('renders title, subjects, and every block with resolved bindings', async () => {
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            results: [
              { data: 120.5, meta: { field: 'price' } },
              { data: { symbol: 'AMD', price: 160 }, meta: {} },
            ],
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => VIEW });
    });

    const { container, unmount } = await mount('semis');
    const html = container.innerHTML;
    expect(html).toContain('Semiconductor Margins');
    expect(html).toContain('NVDA'); // subject chip
    expect(html).toContain('Why margins matter'); // markdown block
    expect(html).toContain('120.5'); // bound metric
    expect(html).toContain('AMD'); // quote card
    expect(html).toContain('Compute block'); // inert placeholder
    await unmount();
  });

  it('shows the missing-view message on 404', async () => {
    fetch.mockResolvedValue({ ok: false, status: 404, json: async () => ({}) });
    const { container, unmount } = await mount('nope');
    expect(container.innerHTML).toContain('No view named');
    await unmount();
  });
});

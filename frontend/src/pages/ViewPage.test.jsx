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

  it('renders no Refresh button when the view has no workflow', async () => {
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
      }
      return Promise.resolve({ ok: true, json: async () => VIEW });
    });
    const { container, unmount } = await mount('semis');
    expect(container.querySelector('[data-testid="view-refresh"]')).toBeNull();
    await unmount();
  });

  it('renders a Refresh button when the view has a workflow', async () => {
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({ ...VIEW, workflow: { prompt: 'refresh me' } }),
      });
    });
    const { container, unmount } = await mount('semis');
    expect(container.querySelector('[data-testid="view-refresh"]')).not.toBeNull();
    await unmount();
  });

  it('POSTs a run, polls to completion, and re-fetches the view on click', async () => {
    let viewFetches = 0;
    let pollCount = 0;
    fetch.mockImplementation((url, opts) => {
      const u = String(url);
      if (u.includes('/api/bindings/resolve')) {
        return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
      }
      if (u.endsWith('/run') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          json: async () => ({ status: 'started', run_id: 'r1' }),
        });
      }
      if (u.includes('/run/r1')) {
        pollCount += 1;
        return Promise.resolve({
          ok: true,
          json: async () => ({ status: pollCount >= 2 ? 'completed' : 'started' }),
        });
      }
      // GET view
      viewFetches += 1;
      return Promise.resolve({
        ok: true,
        json: async () => ({ ...VIEW, workflow: { prompt: 'refresh me' } }),
      });
    });

    vi.useFakeTimers();
    const { container, unmount } = await mount('semis');
    const initialViewFetches = viewFetches;
    const btn = container.querySelector('[data-testid="view-refresh"]');
    expect(btn).not.toBeNull();

    await act(async () => {
      btn.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    // Advance through the poll interval(s) until the run completes.
    await act(async () => {
      await vi.runAllTimersAsync();
    });
    vi.useRealTimers();

    const posts = fetch.mock.calls.filter(
      ([u, o]) => String(u).endsWith('/api/files/views/semis/run') && o?.method === 'POST',
    );
    expect(posts.length).toBe(1);
    expect(pollCount).toBeGreaterThanOrEqual(2);
    expect(viewFetches).toBeGreaterThan(initialViewFetches); // re-fetched after completion
    await unmount();
  });
});

describe('ViewPage — Automation panel (#157)', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const WORKFLOW_VIEW = {
    ...VIEW,
    slug: 'macro',
    blocks: [{ kind: 'markdown', content: '## Macro' }],
    workflow: {
      prompt: 'Weekly macro summary: Fed speakers, CPI/PCE.',
      schedule: '0 22 * * 1-5',
    },
    last_run: { completed_at: '2026-07-16T22:00:00Z', status: 'completed' },
  };

  async function mount(view) {
    fetch.mockImplementation((url) => {
      if (String(url).includes('/api/bindings/resolve')) {
        return Promise.resolve({ ok: true, json: async () => ({ results: [] }) });
      }
      return Promise.resolve({ ok: true, json: async () => view });
    });
    const container = document.createElement('div');
    const root = createRoot(container);
    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={[`/views/${view.slug}`]}>
          <Routes>
            <Route path="views/:slug" element={<ViewPage />} />
          </Routes>
        </MemoryRouter>,
      );
    });
    return { container, unmount: () => act(async () => root.unmount()) };
  }

  it('renders the Automation panel for a workflow-bearing view', async () => {
    const { container, unmount } = await mount(WORKFLOW_VIEW);
    const html = container.innerHTML;
    expect(html).toContain('Automation');
    expect(html).toContain('Weekly macro summary'); // prompt
    expect(html).toContain('Weekdays at 10:00 PM'); // humanized schedule
    expect(html).toContain('Refresh');
    await unmount();
  });

  it('hides the Automation panel when the view has no workflow', async () => {
    const { container, unmount } = await mount({
      ...VIEW,
      blocks: [{ kind: 'markdown', content: '## Plain' }],
    });
    expect(container.innerHTML).not.toContain('Automation');
    await unmount();
  });

  it('enters edit mode and shows a textarea seeded with the prompt', async () => {
    const { container, unmount } = await mount(WORKFLOW_VIEW);
    const editBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Edit prompt',
    );
    expect(editBtn).toBeTruthy();
    await act(async () => editBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    const ta = container.querySelector('textarea');
    expect(ta).toBeTruthy();
    expect(ta.value).toContain('Weekly macro summary');
    await unmount();
  });

  it('saves via a full-view PUT that preserves blocks (not a bare workflow patch)', async () => {
    const { container, unmount } = await mount(WORKFLOW_VIEW);
    const editBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Edit prompt',
    );
    await act(async () => editBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));

    const saveBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Save',
    );
    await act(async () => saveBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));

    const putCall = fetch.mock.calls.find(([, opts]) => opts?.method === 'PUT');
    expect(putCall).toBeTruthy();
    expect(String(putCall[0])).toContain('/api/files/views/macro');
    const body = JSON.parse(putCall[1].body);
    // full-replace: title + blocks travel with the changed workflow prompt
    expect(body.title).toBe(WORKFLOW_VIEW.title);
    expect(body.blocks).toHaveLength(1);
    expect(body.workflow.prompt).toContain('Weekly macro summary');
    expect(body.workflow.schedule).toBe('0 22 * * 1-5');
    await unmount();
  });
});

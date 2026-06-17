import { describe, it, expect, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

// CandlestickChart (pulled in transitively by ChartArtifact) loads themeStore +
// lightweight-charts at module eval; the chart engine is exercised elsewhere, so
// stub it to keep this test focused on artifact routing/normalization.
vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

import ToolResultArtifact from './ToolResultArtifact';

const render = (toolCall) => renderToStaticMarkup(<ToolResultArtifact toolCall={toolCall} />);

describe('ToolResultArtifact', () => {
  it('renders a typed table for a hinted, parseable query_market_data result', () => {
    const output = JSON.stringify({
      columns: ['symbol', 'price'],
      rows: [
        { symbol: 'AAPL', price: 191.23 },
        { symbol: 'MSFT', price: 402.1 },
      ],
      row_count: 2,
      truncated: false,
    });
    const html = render({ tool: 'query_market_data', render_hint: 'table', status: 'done', output });
    expect(html).toContain('<table');
    expect(html).toContain('AAPL');
    expect(html).toContain('symbol');
  });

  it('normalizes the portfolio envelope (positions nested under data)', () => {
    const output = JSON.stringify({
      data: { accounts: ['X1'], positions: [{ symbol: 'TSLA', quantity: 5 }], count: 1 },
      meta: { source: 'portfolio', as_of: '2026-06-08', is_stale: false },
    });
    const html = render({ tool: 'get_portfolio_positions', render_hint: 'table', status: 'done', output });
    expect(html).toContain('<table');
    expect(html).toContain('TSLA');
  });

  it('renders a quote card for get_quote', () => {
    const output = JSON.stringify({
      data: { symbol: 'TSLA', price: 250, change: 3.5, change_percent: 1.42, ma_200: 240 },
      meta: { source: 'yfinance', is_stale: false },
    });
    const html = render({ tool: 'get_quote', render_hint: 'quote_card', status: 'done', output });
    expect(html).toContain('TSLA');
    expect(html).toContain('Above 200-day MA');
  });

  it('falls back to raw output on malformed JSON (no throw)', () => {
    const html = render({ tool: 'x', render_hint: 'table', status: 'done', output: '{not json' });
    expect(html).toContain('raw output');
    expect(html).not.toContain('<table');
  });

  it('falls back when no render_hint is present', () => {
    const output = JSON.stringify({ columns: ['a'], rows: [{ a: 1 }] });
    const html = render({ tool: 'x', status: 'done', output });
    expect(html).toContain('raw output');
  });

  it('falls back on an error envelope', () => {
    const output = JSON.stringify({ data: null, meta: { error: 'rate limited', is_stale: true } });
    const html = render({ tool: 'get_quote', render_hint: 'quote_card', status: 'done', output });
    expect(html).toContain('raw output');
  });
});

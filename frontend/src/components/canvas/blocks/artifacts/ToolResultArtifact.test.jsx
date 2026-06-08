import { describe, it, expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import ToolResultArtifact from './ToolResultArtifact';

const render = (toolCall) => renderToStaticMarkup(<ToolResultArtifact toolCall={toolCall} />);

describe('ToolResultArtifact', () => {
  it('renders a table for a hinted, parseable table result', () => {
    const output = JSON.stringify({
      columns: ['symbol', 'price'],
      rows: [{ symbol: 'AAPL', price: 100 }],
    });
    const html = render({ tool: 'query_market_data', render_hint: 'table', status: 'done', output });
    expect(html).toContain('<table');
    expect(html).toContain('AAPL');
    expect(html).not.toContain('<pre');
  });

  it('renders a quote card for a hinted quote result', () => {
    const output = JSON.stringify({
      data: { symbol: 'TSLA', price: 250, change: 5, change_percent: 2 },
      meta: { source: 'yfinance' },
    });
    const html = render({ tool: 'get_quote', render_hint: 'quote_card', status: 'done', output });
    expect(html).toContain('TSLA');
    expect(html).toContain('yfinance');
    expect(html).not.toContain('<pre');
  });

  it('falls back to a <pre> on malformed JSON without throwing', () => {
    const html = render({ tool: 'query_market_data', render_hint: 'table', status: 'done', output: '{not valid json' });
    expect(html).toContain('<pre');
    expect(html).toContain('not valid json');
  });

  it('falls back to a <pre> when the hint is unknown', () => {
    const output = JSON.stringify({ anything: true });
    const html = render({ tool: 'mystery', render_hint: 'nonexistent', status: 'done', output });
    expect(html).toContain('<pre');
  });
});

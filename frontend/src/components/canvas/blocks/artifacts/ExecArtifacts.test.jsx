import { describe, it, expect, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

import ExecArtifact from './ExecArtifact';
import ExecArtifacts from './ExecArtifacts';

const render = (artifact) => renderToStaticMarkup(<ExecArtifact artifact={artifact} />);

describe('ExecArtifact — one block per render_hint (issue #92)', () => {
  it('renders an image artifact as an <img> pointing at its url', () => {
    const html = render({
      name: 'chart.png',
      render_hint: 'image',
      url: '/api/artifacts/exec/7/chart.png',
    });
    expect(html).toContain('<img');
    expect(html).toContain('/api/artifacts/exec/7/chart.png');
  });

  it('renders a table artifact from inline CSV content', () => {
    const html = render({
      name: 'out.csv',
      render_hint: 'table',
      url: '/api/artifacts/exec/7/out.csv',
      content: 'symbol,price\nAAPL,191.23\nMSFT,402.1\n',
    });
    expect(html).toContain('<table');
    expect(html).toContain('symbol');
    expect(html).toContain('AAPL');
    expect(html).toContain('402.1');
  });

  it('renders a markdown artifact as prose', () => {
    const html = render({
      name: 'note.md',
      render_hint: 'markdown',
      url: '/api/artifacts/exec/7/note.md',
      content: '# Momentum Screen\n\nTop movers today.',
    });
    expect(html).toContain('Momentum Screen');
    expect(html).toContain('<h1');
  });

  it('renders a json artifact as a code block', () => {
    const html = render({
      name: 'data.json',
      render_hint: 'json',
      url: '/api/artifacts/exec/7/data.json',
      content: '{"count": 3}',
    });
    expect(html).toContain('count');
    expect(html).toContain('<pre');
  });

  it('renders a text artifact verbatim', () => {
    const html = render({
      name: 'log.txt',
      render_hint: 'text',
      url: '/api/artifacts/exec/7/log.txt',
      content: 'run complete\n',
    });
    expect(html).toContain('run complete');
    expect(html).toContain('<pre');
  });

  it('renders an html artifact in a sandboxed iframe', () => {
    const html = render({
      name: 'report.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/report.html',
      content: '<b>hi</b>',
    });
    expect(html).toContain('<iframe');
    expect(html).toContain('sandbox');
  });

  it('falls back to a download link when a text artifact has no inline content', () => {
    const html = render({
      name: 'data.parquet',
      render_hint: 'table',
      url: '/api/artifacts/exec/7/data.parquet',
    });
    expect(html).toContain('href="/api/artifacts/exec/7/data.parquet"');
  });

  it('shows the filename for each artifact', () => {
    const html = render({
      name: 'chart.png',
      render_hint: 'image',
      url: '/api/artifacts/exec/7/chart.png',
    });
    expect(html).toContain('chart.png');
  });
});

describe('ExecArtifacts — a block per manifest entry (AC1)', () => {
  it('renders both chart.png and out.csv from an execute_python tool result', () => {
    const toolCall = {
      tool: 'execute_python',
      status: 'done',
      output: JSON.stringify({
        stdout: 'ok',
        artifacts: [
          { name: 'chart.png', render_hint: 'image', url: '/api/artifacts/exec/7/chart.png' },
          {
            name: 'out.csv',
            render_hint: 'table',
            url: '/api/artifacts/exec/7/out.csv',
            content: 'symbol,price\nAAPL,191\n',
          },
        ],
      }),
    };
    const html = renderToStaticMarkup(<ExecArtifacts toolCall={toolCall} />);
    expect(html).toContain('<img');
    expect(html).toContain('<table');
    expect(html).toContain('chart.png');
    expect(html).toContain('out.csv');
  });

  it('renders nothing when there are no artifacts', () => {
    const toolCall = {
      tool: 'execute_python',
      status: 'done',
      output: JSON.stringify({ stdout: 'ok', artifacts: [] }),
    };
    const html = renderToStaticMarkup(<ExecArtifacts toolCall={toolCall} />);
    expect(html).toBe('');
  });

  it('accepts an already-parsed output object', () => {
    const toolCall = {
      tool: 'execute_python',
      status: 'done',
      output: {
        artifacts: [
          { name: 'log.txt', render_hint: 'text', url: '/x', content: 'hello' },
        ],
      },
    };
    const html = renderToStaticMarkup(<ExecArtifacts toolCall={toolCall} />);
    expect(html).toContain('hello');
  });
});

import { describe, it, expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

import HtmlArtifact from './HtmlArtifact';
import ExecArtifact from './ExecArtifact';

const render = (artifact) => renderToStaticMarkup(<HtmlArtifact artifact={artifact} />);

describe('HtmlArtifact — interactive HTML artifact rendering (issue #96)', () => {
  it('renders small inline content via srcDoc', () => {
    const html = render({
      name: 'report.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/report.html',
      content: '<b>hi</b>',
      content_truncated: false,
    });
    expect(html).toContain('<iframe');
    // srcDoc becomes srcdoc in static markup; the doc is inlined.
    expect(html.toLowerCase()).toContain('srcdoc');
    expect(html).toContain('&lt;b&gt;hi&lt;/b&gt;');
  });

  it('enables scripts but WITHOUT same-origin (opaque origin, no app access)', () => {
    const html = render({
      name: 'plot.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/plot.html',
      content: '<script>1</script>',
      content_truncated: false,
    });
    expect(html).toContain('sandbox="allow-scripts"');
    expect(html).not.toContain('allow-same-origin');
  });

  it('renders truncated content from url via src, never as a document', () => {
    const html = render({
      name: 'big.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/big.html',
      content: '<html>clipped at 64KB',
      content_truncated: true,
    });
    expect(html).toContain('src="/api/artifacts/exec/7/big.html"');
    // The truncated inline string must NOT be fed to srcDoc.
    expect(html.toLowerCase()).not.toContain('srcdoc');
    expect(html).not.toContain('clipped at 64KB');
  });

  it('renders via src when inline content is absent (large/binary)', () => {
    const html = render({
      name: 'big.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/big.html',
    });
    expect(html).toContain('src="/api/artifacts/exec/7/big.html"');
    expect(html.toLowerCase()).not.toContain('srcdoc');
  });

  it('gives the frame a generous, user-resizable height', () => {
    const html = render({
      name: 'plot.html',
      render_hint: 'html',
      url: '/api/artifacts/exec/7/plot.html',
      content: '<div>chart</div>',
      content_truncated: false,
    });
    expect(html).toContain('resize-y');
    // Not the old cramped min-h-[12rem].
    expect(html).not.toContain('min-h-[12rem]');
  });

  it('falls back gracefully when both content and url are missing', () => {
    const html = render({
      name: 'orphan.html',
      render_hint: 'html',
    });
    expect(html).not.toContain('<iframe');
  });
});

describe('ExecArtifact routes html to HtmlArtifact (issue #96)', () => {
  it('a truncated html artifact renders from src, not a broken srcDoc', () => {
    const html = renderToStaticMarkup(
      <ExecArtifact
        artifact={{
          name: 'big.html',
          render_hint: 'html',
          url: '/api/artifacts/exec/7/big.html',
          content: '<html>clipped',
          content_truncated: true,
        }}
      />,
    );
    expect(html).toContain('src="/api/artifacts/exec/7/big.html"');
    expect(html.toLowerCase()).not.toContain('srcdoc');
  });

  it('an interactive (scripts) html artifact keeps allow-scripts without same-origin', () => {
    const html = renderToStaticMarkup(
      <ExecArtifact
        artifact={{
          name: 'plot.html',
          render_hint: 'html',
          url: '/api/artifacts/exec/7/plot.html',
          content: '<script>plotly()</script>',
          content_truncated: false,
        }}
      />,
    );
    expect(html).toContain('sandbox="allow-scripts"');
    expect(html).not.toContain('allow-same-origin');
  });
});

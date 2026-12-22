import { describe, it, expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import VerifierDisclosureBlock from './VerifierDisclosureBlock';
import { buildProvenanceMarkdownComponents } from './annotateUnverifiedFigures';

const structuredFail = {
  checks_failed: ['provenance', 'provenance'],
  disclosure: 'Incomplete: numeric result withheld pending provenance.',
  repaired: false,
  total_claims: 10,
  verified_count: 8,
  unverified_count: 2,
  stale_count: 0,
  unverified: [
    { raw: '$14.18', value: 14.18, unit: 'usd', reason: 'not_in_tool_results' },
    { raw: '31.3%', value: 31.3, unit: 'percent', reason: 'not_in_tool_results' },
  ],
  stale: [],
};

const repairedBlock = {
  content: {
    checks_failed: [],
    disclosure: 'Verified.',
    repaired: true,
  },
};

describe('VerifierDisclosureBlock', () => {
  it('renders a compact summary without claiming the answer is withheld', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock disclosure={structuredFail} />);
    expect(html).toContain('2 of 10 figures not from tool results');
    expect(html).not.toContain('Answer withheld');
    expect(html).toContain('Details');
  });

  it('shows repaired label when repaired is true', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={repairedBlock} />);
    expect(html).toContain('Figures re-fetched and verified');
  });

  it('gracefully handles legacy payloads without structured unverified arrays', () => {
    const legacy = {
      content: {
        checks_failed: ['provenance'],
        disclosure: 'Incomplete: numeric result withheld pending provenance.',
        repaired: false,
      },
    };
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={legacy} />);
    expect(html).toContain('Some figures could not be verified against tool results');
    expect(html).not.toContain('Answer withheld');
  });
});

describe('buildProvenanceMarkdownComponents', () => {
  it('tags unverified figures inline without breaking markdown or matching substrings', () => {
    const components = buildProvenanceMarkdownComponents({
      repaired: false,
      unverified: [
        { raw: '$14.18', value: 14.18, unit: 'usd' },
        { raw: '5%', value: 5, unit: 'percent' },
      ],
      stale: [],
    });

    const md = 'Price is **$14.18**, gain is 15% vs benchmark 5%, code `$14.18` stays untouched.';
    const html = renderToStaticMarkup(
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {md}
      </ReactMarkdown>
    );

    // $14.18 in prose is tagged, 5% is tagged
    expect(html).toContain('data-provenance="unverified"');
    // 15% must NOT be split/tagged by the 5% matcher
    expect(html).toContain('gain is 15% vs benchmark');
    // inline code `$14.18` must remain plain <code>$14.18</code>
    expect(html).toContain('<code>$14.18</code>');
  });

  it('returns undefined when repaired or no unverified/stale items exist', () => {
    expect(buildProvenanceMarkdownComponents({ repaired: true, unverified: [{ raw: '$1' }] })).toBeUndefined();
    expect(buildProvenanceMarkdownComponents({ repaired: false, unverified: [], stale: [] })).toBeUndefined();
  });
});

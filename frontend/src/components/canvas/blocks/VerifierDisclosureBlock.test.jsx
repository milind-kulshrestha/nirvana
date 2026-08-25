import { describe, it, expect } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import VerifierDisclosureBlock from './VerifierDisclosureBlock';

const failBlock = {
  content: {
    checks_failed: ['provenance', 'freshness'],
    disclosure: 'Incomplete: numeric result withheld pending provenance.',
    repaired: false,
  },
};

const repairedBlock = {
  content: {
    checks_failed: [],
    disclosure: 'Verified.',
    repaired: true,
  },
};

describe('VerifierDisclosureBlock', () => {
  it('renders the disclosure text', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={failBlock} />);
    expect(html).toContain('Incomplete');
  });

  it('renders a pill for each failed check', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={failBlock} />);
    expect(html).toContain('provenance');
    expect(html).toContain('freshness');
  });

  it('shows repaired label when repaired is true', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={repairedBlock} />);
    expect(html).toContain('Figures re-fetched and verified');
  });

  it('renders no pills when checks_failed is empty', () => {
    const html = renderToStaticMarkup(<VerifierDisclosureBlock block={repairedBlock} />);
    expect(html).not.toContain('provenance');
  });
});

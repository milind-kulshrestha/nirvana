import { describe, it, expect, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import PageHeader from './PageHeader';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
afterEach(() => {
  container?.remove();
  container = null;
});

async function render(ui) {
  container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => root.render(ui));
  return container;
}

describe('PageHeader (#115)', () => {
  it('renders the title', async () => {
    const c = await render(<PageHeader title="Portfolio" />);
    expect(c.querySelector('h1').textContent).toBe('Portfolio');
  });

  it('renders subtitle and actions when provided', async () => {
    const c = await render(
      <PageHeader title="Alerts" subtitle="3 active" actions={<button>New</button>} />,
    );
    expect(c.textContent).toContain('3 active');
    expect(c.querySelector('button').textContent).toBe('New');
  });

  it('omits subtitle/actions when absent', async () => {
    const c = await render(<PageHeader title="Bare" />);
    expect(c.querySelector('p')).toBeNull();
    expect(c.querySelector('button')).toBeNull();
  });
});

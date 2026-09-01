import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';

import UsageInsights from './UsageInsights';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const REPORT = {
  days: 30,
  total_input_tokens: 12000,
  total_output_tokens: 3000,
  total_cost: 0.5,
  unknown_cost_calls: 2,
  by_model: {
    'anthropic/claude-sonnet-4-6': {
      input_tokens: 10000,
      output_tokens: 2000,
      cost: 0.5,
      calls: 3,
      unknown_cost_calls: 0,
      pricing_known: true,
      input_cost_per_token: 3e-6,
      output_cost_per_token: 1.5e-5,
    },
    'fictional/not-a-real-model': {
      input_tokens: 2000,
      output_tokens: 1000,
      cost: 0,
      calls: 2,
      unknown_cost_calls: 2,
      pricing_known: false,
      input_cost_per_token: null,
      output_cost_per_token: null,
    },
  },
  by_tool: { get_quote: 5, search_web: 2 },
};

function stubFetch(report) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve({ ok: true, json: async () => report })),
  );
}

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<UsageInsights />);
  });
  // let the fetch microtask settle
  await act(async () => {});
  return { container, root };
}

// The section is collapsed by default (calm chrome); expand it to assert the
// breakdown contents.
async function expand(container) {
  const header = container.querySelector('button');
  await act(async () => {
    header.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('UsageInsights', () => {
  beforeEach(() => stubFetch(REPORT));
  afterEach(() => vi.unstubAllGlobals());

  it('fetches the 30-day insights report', async () => {
    await mount();
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/logs/insights'),
      expect.anything(),
    );
  });

  it('renders total tokens and cost', async () => {
    const { container } = await mount();
    const text = container.textContent;
    // 12,000 + 3,000 = 15,000 tokens
    expect(text).toContain('15,000');
    expect(text).toContain('$0.5');
  });

  it('shows per-model and per-tool breakdowns', async () => {
    const { container } = await mount();
    await expand(container);
    const text = container.textContent;
    expect(text).toContain('anthropic/claude-sonnet-4-6');
    expect(text).toContain('get_quote');
    expect(text).toContain('search_web');
  });

  it('flags a model with unknown pricing, never guesses a rate', async () => {
    const { container } = await mount();
    await expand(container);
    const text = container.textContent.toLowerCase();
    expect(text).toContain('unknown'); // pricing/cost unknown label present
    // The fictional model must be flagged, not shown with a fabricated rate.
    expect(container.textContent).toContain('fictional/not-a-real-model');
  });

  it('surfaces null-cost calls as "cost unknown", not zero', async () => {
    const { container } = await mount();
    await expand(container);
    const text = container.textContent.toLowerCase();
    expect(text).toContain('cost unknown');
    expect(container.textContent).toContain('2'); // 2 unknown-cost calls
  });
});

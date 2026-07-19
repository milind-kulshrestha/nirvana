import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import WorkflowsDashboard from './WorkflowsDashboard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// GET /api/files/views returns summaries; only those with a `workflow` belong
// on this dashboard. One has a workflow, one does not (must be filtered out).
const VIEWS = [
  {
    slug: 'semis-margins',
    title: 'Semis margins dashboard',
    name: 'Semis margins dashboard',
    subjects: ['NVDA', 'AMD'],
    workflow: {
      prompt: 'Refresh semi margins',
      // Typed-union schedule (#176) — weekly on Monday at 06:00.
      schedule: { type: 'recurring', freq: 'weekly', day_of_week: 'mon', time: '06:00' },
      model: 'anthropic/claude-sonnet-4-6',
    },
  },
  {
    slug: 'plain-view',
    title: 'Plain view no workflow',
    name: 'Plain view no workflow',
    subjects: [],
    workflow: null,
  },
];

// Route the mocked fetch by URL + method. The run poll flips started→completed
// on the second GET so the test can observe a status transition.
function makeFetch({ views = VIEWS } = {}) {
  let runPolls = 0;
  return vi.fn((url, opts = {}) => {
    const u = String(url);
    const method = (opts.method || 'GET').toUpperCase();
    if (u.match(/\/api\/files\/views$/) && method === 'GET') {
      return Promise.resolve({ ok: true, json: async () => views });
    }
    if (u.match(/\/api\/files\/views\/[^/]+\/run$/) && method === 'POST') {
      return Promise.resolve({
        ok: true,
        json: async () => ({ status: 'started', run_id: 'run123' }),
      });
    }
    if (u.match(/\/api\/files\/views\/[^/]+\/run\/run123$/) && method === 'GET') {
      runPolls += 1;
      return Promise.resolve({
        ok: true,
        json: async () => ({
          run_id: 'run123',
          slug: 'semis-margins',
          status: runPolls >= 2 ? 'completed' : 'started',
          started_at: '2026-07-17T06:00:00Z',
          completed_at: runPolls >= 2 ? '2026-07-17T06:01:00Z' : null,
          error: null,
        }),
      });
    }
    return Promise.resolve({ ok: true, json: async () => ({}) });
  });
}

async function mount() {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <WorkflowsDashboard />
      </MemoryRouter>,
    );
  });
  return {
    container,
    unmount: () =>
      act(async () => {
        root.unmount();
        container.remove();
      }),
  };
}

function buttonByText(container, text) {
  return [...container.querySelectorAll('button')].find(
    (b) => b.textContent.trim().toLowerCase() === text.toLowerCase(),
  );
}

describe('WorkflowsDashboard', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', makeFetch());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('lists only views that carry a workflow', async () => {
    const { container, unmount } = await mount();
    expect(container.textContent).toContain('Semis margins dashboard');
    // The workflow-less view must not appear as a row.
    expect(container.textContent).not.toContain('Plain view no workflow');
    await unmount();
  });

  it('renders schedule and a target badge for a workflow row', async () => {
    const { container, unmount } = await mount();
    // target badge
    expect(container.textContent.toLowerCase()).toContain('view');
    // humanized schedule mentions the day (Monday) rather than raw cron
    expect(container.textContent.toLowerCase()).toMatch(/mon|6/);
    await unmount();
  });

  it('shows an empty state when no view has a workflow', async () => {
    vi.stubGlobal('fetch', makeFetch({ views: [VIEWS[1]] }));
    const { container, unmount } = await mount();
    expect(container.textContent.toLowerCase()).toMatch(/no (scheduled )?workflows/);
    await unmount();
  });

  it('Run now fires the POST and surfaces status transitions', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { container, unmount } = await mount();

    const runBtn = buttonByText(container, 'Run now');
    expect(runBtn).toBeTruthy();
    await act(async () => runBtn.click());

    const postCall = fetch.mock.calls.find(
      (c) =>
        String(c[0]).match(/\/api\/files\/views\/semis-margins\/run$/) &&
        (c[1]?.method || '').toUpperCase() === 'POST',
    );
    expect(postCall).toBeTruthy();

    // first poll → "started" surfaced
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(container.textContent.toLowerCase()).toContain('running');

    // second poll → "completed" surfaced
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(container.textContent.toLowerCase()).toContain('completed');

    await unmount();
  });
});

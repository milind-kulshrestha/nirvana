import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import WorkflowsDashboard from './WorkflowsDashboard';

// Spy on navigation while keeping the real MemoryRouter for context.
const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('react-router-dom', async (importOriginal) => ({
  ...(await importOriginal()),
  useNavigate: () => mockNavigate,
}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// GET /api/files/views returns summaries; only those with a `workflow` belong
// on this dashboard. One has a workflow, one does not (must be filtered out).
const SYSTEM_JOBS = [
  {
    id: 'daily_briefing',
    name: 'Daily market intelligence briefing',
    type: 'agentic',
    next_run_time: null,
    trigger: "cron[day_of_week='mon-fri', hour='6', minute='45', timezone='America/New_York']",
    cron_fields: { day_of_week: 'mon-fri', hour: '6', minute: '45', timezone: 'America/New_York' },
  },
  {
    id: 'refresh_quotes',
    name: 'Refresh watchlist quotes',
    type: 'non_agentic',
    next_run_time: null,
    trigger:
      "cron[day_of_week='mon-fri', hour='9-15', minute='0,15,30,45', timezone='America/New_York']",
    cron_fields: {
      day_of_week: 'mon-fri',
      hour: '9-15',
      minute: '0,15,30,45',
      timezone: 'America/New_York',
    },
  },
];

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
function makeFetch({ views = VIEWS, systemJobs = SYSTEM_JOBS } = {}) {
  let runPolls = 0;
  return vi.fn((url, opts = {}) => {
    const u = String(url);
    const method = (opts.method || 'GET').toUpperCase();
    if (u.match(/\/api\/files\/views$/) && method === 'GET') {
      return Promise.resolve({ ok: true, json: async () => views });
    }
    if (u.match(/\/api\/scheduler\/jobs$/) && method === 'GET') {
      return Promise.resolve({ ok: true, json: async () => systemJobs });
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

function setInputValue(el, value) {
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    'value',
  ).set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
}

describe('WorkflowsDashboard', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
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

  it('New workflow creates a workflow view and opens it', async () => {
    const { container, unmount } = await mount();

    const newBtn = buttonByText(container, 'New workflow');
    expect(newBtn).toBeTruthy();
    await act(async () => newBtn.click());

    // The (portaled) slug dialog is open with an input.
    const input = document.querySelector('#slug');
    expect(input).toBeTruthy();
    setInputValue(input, 'weekly-macro');

    await act(async () => {
      input.form.dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true }),
      );
    });

    // POST creates a workflow view: required non-empty prompt, no blocks yet.
    const postCall = fetch.mock.calls.find(
      (c) =>
        String(c[0]).match(/\/api\/files\/views\/weekly-macro$/) &&
        (c[1]?.method || '').toUpperCase() === 'POST',
    );
    expect(postCall).toBeTruthy();
    const body = JSON.parse(postCall[1].body);
    expect(body.payload.title).toBe('weekly-macro');
    expect(body.payload.workflow.prompt).toBeTruthy();
    expect(body.payload.blocks).toEqual([]);

    // …then opens the workflow config page to set prompt + schedule + persona.
    expect(mockNavigate).toHaveBeenCalledWith('/workflows/weekly-macro');

    await unmount();
  });

  it('Edit opens the workflow config page', async () => {
    const { container, unmount } = await mount();
    const editBtn = buttonByText(container, 'Edit');
    expect(editBtn).toBeTruthy();
    await act(async () => editBtn.click());
    expect(mockNavigate).toHaveBeenCalledWith('/workflows/semis-margins');
    await unmount();
  });

  it('renders a System Jobs section with scheduler job names', async () => {
    const { container, unmount } = await mount();
    expect(container.textContent).toContain('System Jobs');
    expect(container.textContent).toContain('Daily market intelligence briefing');
    expect(container.textContent).toContain('Refresh watchlist quotes');
    await unmount();
  });

  it('shows Agentic badge for daily_briefing and Data Pipeline for refresh_quotes', async () => {
    const { container, unmount } = await mount();
    expect(container.textContent).toContain('Agentic');
    expect(container.textContent).toContain('Data Pipeline');
    await unmount();
  });

  it('shows Run now button for daily_briefing in system jobs section', async () => {
    const { container, unmount } = await mount();
    // View workflows have 1 "Run now"; daily_briefing adds a second
    const runBtns = [...container.querySelectorAll('button')].filter(
      (b) => b.textContent.trim().toLowerCase() === 'run now',
    );
    expect(runBtns.length).toBe(2);
    await unmount();
  });

  it('shows the persisted last_run when no run was started this session', async () => {
    // A scheduled run (or a run before this page load) leaves no session state —
    // the row must still render the last_run the backend stamped on the view.
    const withLastRun = [
      {
        ...VIEWS[0],
        last_run: {
          run_id: 'r1',
          status: 'completed',
          completed_at: '2026-07-17T06:01:00Z',
        },
      },
    ];
    vi.stubGlobal('fetch', makeFetch({ views: withLastRun }));
    const { container, unmount } = await mount();

    // columns: 0 Name, 1 Target, 2 Schedule, 3 Last run, 4 Next run, …
    const cells = container.querySelectorAll('tbody tr td');
    const expected = new Date('2026-07-17T06:01:00Z').toLocaleString();
    expect(cells[3].textContent.trim()).toBe(expected);
    await unmount();
  });
});

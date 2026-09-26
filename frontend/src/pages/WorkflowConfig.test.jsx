import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

import WorkflowConfig from './WorkflowConfig';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// A workflow-bearing view: typed-union schedule + full persona (#176/#174).
const WORKFLOW_VIEW = {
  slug: 'macro',
  title: 'Macro weekly',
  description: 'Weekly macro',
  subjects: ['SPY'],
  schema_version: 1,
  blocks: [{ kind: 'markdown', content: '## Macro' }],
  workflow: {
    prompt: 'Weekly macro summary: Fed speakers, CPI/PCE.',
    schedule: { type: 'recurring', freq: 'weekly', day_of_week: 'fri', time: '22:00' },
    agent_slug: 'macro-analyst',
    model: 'anthropic/claude-sonnet-4-6',
    skill_slugs: ['factor-screen'],
    custom_instruction_slugs: ['house-style'],
  },
  last_run: { completed_at: '2026-07-16T22:00:00Z', status: 'completed' },
};

const SCHEDULE_OPTIONS = {
  types: ['recurring', 'event'],
  freqs: ['daily', 'weekly', 'monthly', 'quarterly', 'annual'],
  days_of_week: ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'],
  day_of_month: { min: 1, max: 28, special: ['last'] },
  event_types: ['earnings'],
  event_offsets: ['same_day_evening', 'next_morning'],
};

function makeFetch(view = WORKFLOW_VIEW, { putResponse } = {}) {
  return vi.fn((url, opts = {}) => {
    const u = String(url);
    if (u.includes('/api/settings/schedule-options')) {
      return Promise.resolve({ ok: true, json: async () => SCHEDULE_OPTIONS });
    }
    if (opts.method === 'PUT') {
      return Promise.resolve(putResponse || { ok: true, json: async () => view });
    }
    if (u.match(/\/api\/files\/views\/[^/?]+$/)) {
      return Promise.resolve({ ok: true, json: async () => view });
    }
    // models, agents, and any other list endpoint CompositionChips touches.
    return Promise.resolve({ ok: true, json: async () => [] });
  });
}

async function mount(slug = 'macro') {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[`/workflows/${slug}`]}>
        <Routes>
          <Route path="workflows/:slug" element={<WorkflowConfig />} />
        </Routes>
      </MemoryRouter>,
    );
  });
  return { container, unmount: () => act(async () => root.unmount()) };
}

describe('WorkflowConfig', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', makeFetch());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('seeds the prompt and schedule from the fetched view', async () => {
    const { container, unmount } = await mount();
    const ta = container.querySelector('textarea');
    expect(ta).toBeTruthy();
    expect(ta.value).toContain('Weekly macro summary');
    // Config page is always editing — the schedule editor is present, seeded.
    const freq = container.querySelector('select[aria-label="Frequency"]');
    expect(freq).toBeTruthy();
    expect(freq.value).toBe('weekly');
    await unmount();
  });

  it('saves via a full-view PUT that round-trips every persona field', async () => {
    const { container, unmount } = await mount();

    const ta = container.querySelector('textarea');
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype,
        'value',
      ).set;
      setter.call(ta, 'Edited macro prompt');
      ta.dispatchEvent(new Event('input', { bubbles: true }));
    });

    const saveBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Save',
    );
    await act(async () => saveBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));

    const putCall = fetch.mock.calls.find(([, opts]) => opts?.method === 'PUT');
    expect(putCall).toBeTruthy();
    expect(String(putCall[0])).toContain('/api/files/views/macro');
    const body = JSON.parse(putCall[1].body).payload; // ViewWriteRequest wraps the view
    // full-replace: title + blocks travel with the workflow
    expect(body.title).toBe('Macro weekly');
    expect(body.blocks).toHaveLength(1);
    // every persona field survives; only the prompt changed
    expect(body.workflow.prompt).toBe('Edited macro prompt');
    expect(body.workflow.agent_slug).toBe('macro-analyst');
    expect(body.workflow.model).toBe('anthropic/claude-sonnet-4-6');
    expect(body.workflow.skill_slugs).toEqual(['factor-screen']);
    expect(body.workflow.custom_instruction_slugs).toEqual(['house-style']);
    expect(body.workflow.schedule).toEqual({
      type: 'recurring',
      freq: 'weekly',
      day_of_week: 'fri',
      time: '22:00',
    });
    await unmount();
  });

  it('surfaces a 422 validation detail inline', async () => {
    vi.stubGlobal(
      'fetch',
      makeFetch(WORKFLOW_VIEW, {
        putResponse: {
          ok: false,
          status: 422,
          json: async () => ({ detail: "'schedule.freq' must be one of daily, weekly" }),
        },
      }),
    );
    const { container, unmount } = await mount();
    const saveBtn = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim() === 'Save',
    );
    await act(async () => saveBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));

    expect(container.innerHTML).toContain("'schedule.freq' must be one of daily, weekly");
    await unmount();
  });
});

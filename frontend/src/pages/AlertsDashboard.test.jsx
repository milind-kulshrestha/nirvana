import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import AlertsDashboard from './AlertsDashboard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const CONDITIONS = {
  conditions: [
    {
      condition_type: 'price_above',
      label: 'Price above',
      param_schema: { threshold: { type: 'number', required: true, label: 'Threshold price' } },
    },
    {
      condition_type: 'price_below',
      label: 'Price below',
      param_schema: { threshold: { type: 'number', required: true, label: 'Threshold price' } },
    },
  ],
};

const ALERTS = {
  alerts: [
    {
      id: 7,
      symbol: 'AAPL',
      condition_type: 'price_above',
      params: { threshold: 200 },
      repeat: false,
      status: 'triggered',
      message: 'breakout',
      last_triggered_at: '2026-06-30T14:00:00Z',
      created_at: '2026-06-01T00:00:00Z',
    },
  ],
};

// Route the mocked fetch by URL + method so create/edit/delete are observable.
function makeFetch({ alerts = ALERTS } = {}) {
  return vi.fn((url, opts = {}) => {
    const u = String(url);
    const method = (opts.method || 'GET').toUpperCase();
    if (u.includes('/api/alerts/conditions')) {
      return Promise.resolve({ ok: true, json: async () => CONDITIONS });
    }
    if (u.match(/\/api\/alerts$/) && method === 'GET') {
      return Promise.resolve({ ok: true, json: async () => alerts });
    }
    if (u.match(/\/api\/alerts$/) && method === 'POST') {
      return Promise.resolve({ ok: true, status: 201, json: async () => ({ id: 8 }) });
    }
    if (u.match(/\/api\/alerts\/\d+$/) && method === 'PATCH') {
      return Promise.resolve({ ok: true, json: async () => ({ id: 7, status: 'armed' }) });
    }
    if (u.match(/\/api\/alerts\/\d+$/) && method === 'DELETE') {
      return Promise.resolve({ ok: true, status: 204, json: async () => ({}) });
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
        <AlertsDashboard />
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
  const proto =
    el.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
}

describe('AlertsDashboard', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', makeFetch());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('fetches alerts and conditions on mount', async () => {
    const { unmount } = await mount();
    const urls = fetch.mock.calls.map((c) => String(c[0]));
    expect(urls.some((u) => u.match(/\/api\/alerts$/))).toBe(true);
    expect(urls.some((u) => u.includes('/api/alerts/conditions'))).toBe(true);
    await unmount();
  });

  it('renders an alert row with symbol, status, and last-fired', async () => {
    const { container, unmount } = await mount();
    const html = container.innerHTML;
    expect(html).toContain('AAPL');
    expect(html.toLowerCase()).toContain('triggered');
    expect(container.textContent).toMatch(/2026/); // last_triggered date rendered
    await unmount();
  });

  it('shows an empty state when there are no alerts', async () => {
    vi.stubGlobal('fetch', makeFetch({ alerts: { alerts: [] } }));
    const { container, unmount } = await mount();
    expect(container.textContent.toLowerCase()).toMatch(/no alerts/);
    await unmount();
  });

  it('opens the create form with a registry-driven condition dropdown and threshold input', async () => {
    const { container, unmount } = await mount();
    const newBtn = buttonByText(container, 'New Alert');
    expect(newBtn).toBeTruthy();
    await act(async () => newBtn.click());

    const select = container.querySelector('select');
    expect(select).toBeTruthy();
    const optionValues = [...select.options].map((o) => o.value);
    expect(optionValues).toContain('price_above');
    expect(optionValues).toContain('price_below');
    // threshold param input rendered from the schema
    expect(container.querySelector('input[name="threshold"]')).toBeTruthy();
    await unmount();
  });

  it('creates an alert (POST) from the form', async () => {
    const { container, unmount } = await mount();
    await act(async () => buttonByText(container, 'New Alert').click());

    setInputValue(container.querySelector('input[name="symbol"]'), 'MSFT');
    setInputValue(container.querySelector('select'), 'price_above');
    setInputValue(container.querySelector('input[name="threshold"]'), '250');

    await act(async () => buttonByText(container, 'Create').click());

    const postCall = fetch.mock.calls.find(
      (c) => String(c[0]).match(/\/api\/alerts$/) && (c[1]?.method || '').toUpperCase() === 'POST',
    );
    expect(postCall).toBeTruthy();
    const body = JSON.parse(postCall[1].body);
    expect(body.symbol).toBe('MSFT');
    expect(body.condition_type).toBe('price_above');
    expect(body.params.threshold).toBe(250);
    await unmount();
  });

  it('re-arms a triggered alert (PATCH rearm)', async () => {
    const { container, unmount } = await mount();
    const rearm = buttonByText(container, 'Re-arm');
    expect(rearm).toBeTruthy();
    await act(async () => rearm.click());

    const patchCall = fetch.mock.calls.find(
      (c) => (c[1]?.method || '').toUpperCase() === 'PATCH',
    );
    expect(patchCall).toBeTruthy();
    expect(JSON.parse(patchCall[1].body).rearm).toBe(true);
    await unmount();
  });

  it('edits an alert params/message via the inline editor (PATCH)', async () => {
    const { container, unmount } = await mount();
    await act(async () => buttonByText(container, 'Edit').click());

    const threshold = container.querySelector('input[name="threshold"]');
    expect(threshold).toBeTruthy();
    setInputValue(threshold, '300');
    await act(async () => buttonByText(container, 'Save').click());

    const patchCall = fetch.mock.calls.find(
      (c) => (c[1]?.method || '').toUpperCase() === 'PATCH',
    );
    expect(patchCall).toBeTruthy();
    expect(JSON.parse(patchCall[1].body).params.threshold).toBe(300);
    await unmount();
  });

  it('deletes an alert (DELETE) only after confirming', async () => {
    const { container, unmount } = await mount();
    const del = buttonByText(container, 'Delete');
    expect(del).toBeTruthy();
    await act(async () => del.click());

    // Clicking delete must NOT fire the request — it opens a confirm dialog.
    expect(
      fetch.mock.calls.find((c) => (c[1]?.method || '').toUpperCase() === 'DELETE'),
    ).toBeFalsy();

    // Confirm in the (portaled) dialog.
    const dialog = document.querySelector('[role="dialog"]');
    expect(dialog).toBeTruthy();
    const confirmBtn = [...dialog.querySelectorAll('button')].find(
      (b) => b.textContent.trim().toLowerCase() === 'delete',
    );
    await act(async () => confirmBtn.click());

    const delCall = fetch.mock.calls.find(
      (c) => (c[1]?.method || '').toUpperCase() === 'DELETE',
    );
    expect(delCall).toBeTruthy();
    expect(String(delCall[0])).toMatch(/\/api\/alerts\/7$/);
    await unmount();
  });

  it('filters alerts by status tab and symbol query', async () => {
    vi.stubGlobal(
      'fetch',
      makeFetch({
        alerts: {
          alerts: [
            ...ALERTS.alerts,
            {
              id: 8,
              symbol: 'NVDA',
              condition_type: 'price_below',
              params: { threshold: 100 },
              repeat: false,
              status: 'armed',
              message: 'dip buy',
              last_triggered_at: null,
              created_at: '2026-06-02T00:00:00Z',
            },
          ],
        },
      }),
    );
    const { container, unmount } = await mount();
    expect(container.textContent).toContain('AAPL');
    expect(container.textContent).toContain('NVDA');

    const armedTab = [...container.querySelectorAll('button')].find(
      (b) => b.textContent.trim().startsWith('Armed'),
    );
    expect(armedTab).toBeTruthy();
    await act(async () => armedTab.click());

    expect(container.textContent).toContain('NVDA');
    expect(container.textContent).not.toContain('AAPL');
    await unmount();
  });
});

import { describe, it, expect, afterEach, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import ApiKeysPage from './ApiKeysPage';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ADVANCED = ['anthropic_api_key', 'openai_api_key', 'google_api_key', 'groq_api_key', 'zai_api_key'];
const ALWAYS = ['openrouter_api_key', 'tavily_api_key', 'exa_api_key', 'fred_api_key', 'kalshi_api_key_id', 'kalshi_private_key_pem'];

let container;
afterEach(() => {
  container?.remove();
  container = null;
  vi.restoreAllMocks();
});

function mockFetch(settings = {}) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, opts) => ({
    ok: true,
    json: async () => (opts?.method === 'PUT' ? { ...settings, ...JSON.parse(opts.body) } : settings),
  }));
}

async function render() {
  container = document.createElement('div');
  document.body.appendChild(container);
  await act(async () => createRoot(container).render(<ApiKeysPage />));
  return container;
}

function type(input, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  setter.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

const button = (el, text) => [...el.querySelectorAll('button')].find((b) => b.textContent.trim() === text);
const has = (el, id) => !!el.querySelector(`#${id}`);

describe('ApiKeysPage', () => {
  it('puts OpenRouter first and collapses direct provider keys under Advanced', async () => {
    mockFetch();
    const el = await render();
    expect(el.querySelector('input').id).toBe('openrouter_api_key');
    for (const id of ALWAYS) expect(has(el, id)).toBe(true);
    for (const id of ADVANCED) expect(has(el, id)).toBe(false);
    expect(button(el, 'Advanced').getAttribute('aria-expanded')).toBe('false');
  });

  it('toggles the Advanced section, keeping every provider field and the Anthropic Test button', async () => {
    mockFetch();
    const el = await render();
    await act(async () => button(el, 'Advanced').click());
    expect(button(el, 'Advanced').getAttribute('aria-expanded')).toBe('true');
    for (const id of [...ALWAYS, ...ADVANCED]) expect(has(el, id)).toBe(true);
    expect(button(el, 'Test')).toBeTruthy();

    await act(async () => button(el, 'Advanced').click());
    for (const id of ADVANCED) expect(has(el, id)).toBe(false);
  });

  it('saves the OpenRouter key as openrouter_api_key', async () => {
    const fetchMock = mockFetch();
    const el = await render();
    await act(async () => type(el.querySelector('#openrouter_api_key'), 'sk-or-v1-test'));
    await act(async () => button(el, 'Save').click());
    const put = fetchMock.mock.calls.find(([, o]) => o?.method === 'PUT');
    expect(JSON.parse(put[1].body)).toEqual({ openrouter_api_key: 'sk-or-v1-test' });
  });

  it('still displays and saves direct keys under Advanced', async () => {
    const fetchMock = mockFetch({ anthropic_api_key: 'sk-...xyz' });
    const el = await render();
    await act(async () => button(el, 'Advanced').click());
    expect(el.textContent).toContain('sk-...xyz');
    await act(async () => type(el.querySelector('#groq_api_key'), 'gsk_test'));
    await act(async () => button(el, 'Save').click());
    const put = fetchMock.mock.calls.find(([, o]) => o?.method === 'PUT');
    expect(JSON.parse(put[1].body)).toEqual({ groq_api_key: 'gsk_test' });
  });
});

import { describe, it, expect, afterEach, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import OnboardingWizard from './OnboardingWizard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
afterEach(() => {
  container?.remove();
  container = null;
  vi.restoreAllMocks();
});

async function render(ui) {
  container = document.createElement('div');
  document.body.appendChild(container);
  await act(async () => createRoot(container).render(ui));
  return container;
}

function type(input, value) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  setter.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

const button = (el, text) => [...el.querySelectorAll('button')].find((b) => b.textContent.includes(text));

describe('OnboardingWizard', () => {
  it('completes with only an OpenRouter key, saved as openrouter_api_key', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({}) });
    const onComplete = vi.fn();
    const el = await render(<OnboardingWizard missingKeys={['openrouter_api_key']} onComplete={onComplete} />);

    expect(el.textContent).toContain('OpenRouter');
    expect(el.textContent).toContain('Step 1 of 2');
    await act(async () => type(el.querySelector('#onboarding-key'), 'sk-or-v1-test'));
    await act(async () => button(el, 'Continue').click());

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ openrouter_api_key: 'sk-or-v1-test' });

    expect(el.textContent).toContain("You're All Set!");
    await act(async () => button(el, 'Get Started').click());
    expect(onComplete).toHaveBeenCalled();
  });
});

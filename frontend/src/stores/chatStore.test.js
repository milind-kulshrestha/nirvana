import { describe, it, expect, beforeEach, vi } from 'vitest';

// Minimal localStorage mock
const store = {};
const localStorageMock = {
  getItem: (k) => store[k] ?? null,
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
Object.defineProperty(globalThis, 'localStorage', { value: localStorageMock, writable: true });

describe('chatStore model selection', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('has selectedModel in initial state', async () => {
    const { default: useChatStore } = await import('./chatStore');
    expect(useChatStore.getState().selectedModel).toBeDefined();
  });

  it('setSelectedModel updates state and persists to localStorage', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedModel('gpt-4o');
    expect(useChatStore.getState().selectedModel).toBe('gpt-4o');
    expect(localStorage.getItem('nirvana_selected_model')).toBe('gpt-4o');
  });
});

describe('chatStore agent selection', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('selectedAgent is null in initial state when localStorage is empty', async () => {
    const { default: useChatStore } = await import('./chatStore');
    expect(useChatStore.getState().selectedAgent).toBeNull();
  });

  it('setSelectedAgent persists slug to localStorage', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedAgent('macro-strategist');
    expect(useChatStore.getState().selectedAgent).toBe('macro-strategist');
    expect(localStorage.getItem('nirvana_selected_agent')).toBe('macro-strategist');
  });

  it('setSelectedAgent(null) clears localStorage', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedAgent('macro-strategist');
    useChatStore.getState().setSelectedAgent(null);
    expect(useChatStore.getState().selectedAgent).toBeNull();
    expect(localStorage.getItem('nirvana_selected_agent')).toBeNull();
  });

  it('selectConversation seeds selectedAgent from the conversation list', async () => {
    const { default: useChatStore } = await import('./chatStore');
    // Mock fetch to short-circuit the messages call inside selectConversation
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve([]) }));
    useChatStore.setState({
      conversations: [
        { id: 1, title: 't', agent_slug: 'contrarian-bear', model: 'gpt-4o' },
      ],
    });
    await useChatStore.getState().selectConversation(1);
    expect(useChatStore.getState().selectedAgent).toBe('contrarian-bear');
    expect(useChatStore.getState().selectedModel).toBe('gpt-4o');
  });
});

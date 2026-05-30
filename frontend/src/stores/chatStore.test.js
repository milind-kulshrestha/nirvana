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

describe('chatStore skills + instructions', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('selectedSkills + selectedInstructions default to empty arrays', async () => {
    const { default: useChatStore } = await import('./chatStore');
    expect(useChatStore.getState().selectedSkills).toEqual([]);
    expect(useChatStore.getState().selectedInstructions).toEqual([]);
  });

  it('setSelectedSkills persists JSON to localStorage', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedSkills(['bear-case', 'research-stock']);
    expect(useChatStore.getState().selectedSkills).toEqual(['bear-case', 'research-stock']);
    expect(JSON.parse(localStorage.getItem('nirvana_selected_skills'))).toEqual([
      'bear-case',
      'research-stock',
    ]);
  });

  it('setSelectedSkills([]) clears the persisted key', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedSkills(['x']);
    useChatStore.getState().setSelectedSkills([]);
    expect(useChatStore.getState().selectedSkills).toEqual([]);
    expect(localStorage.getItem('nirvana_selected_skills')).toBeNull();
  });

  it('setSelectedAgent with agentRecord auto-fills defaults', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedAgent('macro-strategist', {
      slug: 'macro-strategist',
      default_skills: ['yield-curve-read'],
      default_custom_instructions: ['show-citations'],
    });
    const s = useChatStore.getState();
    expect(s.selectedAgent).toBe('macro-strategist');
    expect(s.selectedSkills).toEqual(['yield-curve-read']);
    expect(s.selectedInstructions).toEqual(['show-citations']);
  });

  it('setSelectedAgent(null) clears skills + instructions', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState().setSelectedSkills(['x']);
    useChatStore.getState().setSelectedInstructions(['y']);
    useChatStore.getState().setSelectedAgent(null);
    const s = useChatStore.getState();
    expect(s.selectedAgent).toBeNull();
    expect(s.selectedSkills).toEqual([]);
    expect(s.selectedInstructions).toEqual([]);
  });

  it('selectConversation seeds skills + instructions from the row', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve([]) }));
    useChatStore.setState({
      conversations: [
        {
          id: 7,
          title: 't',
          agent_slug: 'a',
          model: 'm',
          skill_slugs: ['s1'],
          custom_instruction_slugs: ['ci1'],
        },
      ],
    });
    await useChatStore.getState().selectConversation(7);
    expect(useChatStore.getState().selectedSkills).toEqual(['s1']);
    expect(useChatStore.getState().selectedInstructions).toEqual(['ci1']);
  });
});

describe('chatStore Send-to-AI thread reset + attachment', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('clearMessages drops conversation id, messages, pending actions, and error', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      currentConversationId: 42,
      messages: [{ id: 1, role: 'user', content: 'hi' }],
      pendingActions: [{ id: 1, description: 'x' }],
      error: 'boom',
    });
    useChatStore.getState().clearMessages();
    const s = useChatStore.getState();
    expect(s.currentConversationId).toBeNull();
    expect(s.messages).toEqual([]);
    expect(s.pendingActions).toEqual([]);
    expect(s.error).toBeNull();
  });

  it('sendMessage attaches component_context to the optimistic user message', async () => {
    const { default: useChatStore } = await import('./chatStore');
    // Mock fetch to return a body whose reader yields once and closes — enough
    // to let sendMessage push the optimistic user message and start streaming.
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: () => Promise.resolve({ done: true, value: undefined }),
          }),
        },
      }),
    );

    const context = {
      componentId: 'stock-AAPL',
      data: { type: 'stock', symbol: 'AAPL', price: 187.32 },
    };
    await useChatStore.getState().sendMessage('Analyze AAPL', context);

    const msgs = useChatStore.getState().messages;
    const userMsg = msgs.find((m) => m.role === 'user');
    expect(userMsg).toBeDefined();
    expect(userMsg.metadata).toEqual({ component_context: context.data });
  });

  it('sendMessage without context leaves metadata null', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: () => Promise.resolve({ done: true, value: undefined }),
          }),
        },
      }),
    );
    await useChatStore.getState().sendMessage('Just a question');
    const userMsg = useChatStore.getState().messages.find((m) => m.role === 'user');
    expect(userMsg.metadata).toBeNull();
  });
});

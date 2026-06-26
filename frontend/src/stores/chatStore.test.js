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

// Helper: build a fake SSE Response body from an array of event objects.
function sseResponse(events) {
  const chunks = events.map(
    (e) => `data: ${JSON.stringify(e)}\n\n`
  );
  let i = 0;
  const encoder = new TextEncoder();
  return {
    ok: true,
    body: {
      getReader: () => ({
        read: () =>
          i < chunks.length
            ? Promise.resolve({ done: false, value: encoder.encode(chunks[i++]) })
            : Promise.resolve({ done: true, value: undefined }),
      }),
    },
  };
}

describe('chatStore confirmAction resume (GH #19)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('streams confirm, removes the chip, and resumes assistant tokens', async () => {
    const { default: useChatStore } = await import('./chatStore');
    // Seed a pending action chip.
    useChatStore.setState({
      pendingActions: [{ id: 42, action_type: 'create_watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) {
        return Promise.resolve(
          sseResponse([
            { type: 'action_executed', action_id: 42, action_type: 'create_watchlist' },
            { type: 'token', content: 'Done — ' },
            { type: 'token', content: 'created it.' },
            { type: 'done', conversation_id: 7 },
          ])
        );
      }
      // loadConversations call in finally
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    const ok = await useChatStore.getState().confirmAction(42);
    expect(ok).toBe(true);

    const s = useChatStore.getState();
    // Chip cleared by action_executed.
    expect(s.pendingActions.find((a) => a.id === 42)).toBeUndefined();
    // Assistant continuation streamed into its own bubble.
    const assistant = s.messages.find((m) => m.role === 'assistant');
    expect(assistant.content).toBe('Done — created it.');
    expect(s.currentConversationId).toBe(7);
  });

  it('emits a state-changed event so data views refetch', async () => {
    const { default: useChatStore, STATE_CHANGED_EVENT } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 9, action_type: 'add_to_watchlist' }],
      messages: [],
    });

    const seen = [];
    const handler = (e) => seen.push(e.detail);
    window.addEventListener(STATE_CHANGED_EVENT, handler);

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              { type: 'action_executed', action_id: 9, action_type: 'add_to_watchlist' },
              { type: 'done', conversation_id: 1 },
            ])
          )
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );

    await useChatStore.getState().confirmAction(9);
    window.removeEventListener(STATE_CHANGED_EVENT, handler);

    expect(seen.length).toBe(1);
    expect(seen[0].resources).toContain('watchlists');
  });

  it('clears the chip and surfaces the error when the confirmed action fails (GH #28)', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 13, action_type: 'add_to_watchlist' }],
      messages: [],
      error: null,
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              {
                type: 'action_failed',
                action_id: 13,
                action_type: 'add_to_watchlist',
                message: 'Watchlist not found',
              },
              { type: 'token', content: "That list doesn't exist — " },
              { type: 'token', content: 'want me to create it?' },
              { type: 'done', conversation_id: 4 },
            ])
          )
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );

    const ok = await useChatStore.getState().confirmAction(13);
    expect(ok).toBe(true);

    const s = useChatStore.getState();
    // The stuck chip is dropped even though the action failed.
    expect(s.pendingActions.find((a) => a.id === 13)).toBeUndefined();
    // The tool error is surfaced inline in the transcript (GH #60), not as the
    // transient banner — so a reload-able record sits at the failure point.
    const errMsg = s.messages.find((m) => m.role === 'error');
    expect(errMsg).toBeDefined();
    expect(errMsg.content).toBe('Watchlist not found');
    // No duplicate display: the dismissible banner is not also set.
    expect(s.error).toBeNull();
    // The agent's reactive continuation still streamed.
    const assistant = s.messages.find((m) => m.role === 'assistant');
    expect(assistant.content).toBe("That list doesn't exist — want me to create it?");
  });

  it('_applyStreamEvent(action_failed) appends an error message and drops the chip (GH #60)', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 21, action_type: 'add_to_watchlist' }],
      messages: [{ id: 'a1', role: 'assistant', content: 'before' }],
      error: null,
    });

    useChatStore.getState()._applyStreamEvent({
      type: 'action_failed',
      action_id: 21,
      action_type: 'add_to_watchlist',
      message: 'provider exploded',
    });

    const s = useChatStore.getState();
    // Chip dropped (no hang) — existing #28 behavior preserved.
    expect(s.pendingActions.find((a) => a.id === 21)).toBeUndefined();
    // Error appended to the transcript at the failure point, after history.
    expect(s.messages).toHaveLength(2);
    expect(s.messages[1]).toMatchObject({
      role: 'error',
      content: 'provider exploded',
    });
    // The transient banner is not also set (no duplicate display).
    expect(s.error).toBeNull();
  });
});

describe('chatStore action_executed resource refresh (GH #22)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  async function emitAndCapture(event) {
    const { default: useChatStore, STATE_CHANGED_EVENT } = await import('./chatStore');
    const seen = [];
    const handler = (e) => seen.push(e.detail);
    window.addEventListener(STATE_CHANGED_EVENT, handler);
    useChatStore.getState()._applyStreamEvent({ type: 'action_executed', ...event });
    window.removeEventListener(STATE_CHANGED_EVENT, handler);
    return seen;
  }

  it('uses the authoritative resources from the event when provided', async () => {
    // A tool whose name carries no recognizable keyword still refreshes the
    // right view because the backend declares the resource.
    const seen = await emitAndCapture({
      action_id: 1,
      action_type: 'rebalance_sleeve',
      resources: ['portfolio'],
    });
    expect(seen).toHaveLength(1);
    expect(seen[0].resources).toEqual(['portfolio']);
  });

  it('falls back to the keyword heuristic when the event omits resources', async () => {
    const seen = await emitAndCapture({
      action_id: 2,
      action_type: 'add_to_watchlist',
    });
    expect(seen[0].resources).toEqual(['watchlists']);
  });

  it('emits no bogus resource for an unmapped action with no declared resources', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const seen = await emitAndCapture({
      action_id: 3,
      action_type: 'some_future_tool',
    });
    // Previously returned [action_type] — a string no page subscribes to, which
    // silently skipped refresh. Now it's explicitly empty and logged.
    expect(seen[0].resources).toEqual([]);
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });
});

describe('chatStore confirmAction failure rollback (GH #21)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('keeps the pending chip and leaves no empty bubble when confirm returns non-OK', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 5, action_type: 'create_watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve({ ok: false, status: 500 })
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );

    const ok = await useChatStore.getState().confirmAction(5);
    expect(ok).toBe(false);

    const s = useChatStore.getState();
    // Chip must survive so the user can retry or reject.
    expect(s.pendingActions.find((a) => a.id === 5)).toBeDefined();
    // No ghost assistant bubble left in the transcript.
    expect(s.messages.filter((m) => m.role === 'assistant')).toHaveLength(0);
    expect(s.error).toBeTruthy();
    expect(s.isStreaming).toBe(false);
  });

  it('keeps the pending chip when the network request throws', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 6, action_type: 'create_watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.reject(new Error('network down'))
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );

    const ok = await useChatStore.getState().confirmAction(6);
    expect(ok).toBe(false);

    const s = useChatStore.getState();
    expect(s.pendingActions.find((a) => a.id === 6)).toBeDefined();
    expect(s.messages.filter((m) => m.role === 'assistant')).toHaveLength(0);
    expect(s.error).toBeTruthy();
  });

  it('leaves no empty assistant bubble when the resumed agent streams no text', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 8, action_type: 'create_watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              { type: 'action_executed', action_id: 8, action_type: 'create_watchlist' },
              { type: 'done', conversation_id: 3 },
            ])
          )
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) })
    );

    const ok = await useChatStore.getState().confirmAction(8);
    expect(ok).toBe(true);

    const s = useChatStore.getState();
    // action_executed cleared the chip.
    expect(s.pendingActions.find((a) => a.id === 8)).toBeUndefined();
    // No text streamed → no assistant bubble at all.
    expect(s.messages.filter((m) => m.role === 'assistant')).toHaveLength(0);
  });

  it('sendMessage leaves no empty assistant bubble when no tokens stream', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: () => Promise.resolve({ done: true, value: undefined }),
          }),
        },
      })
    );

    await useChatStore.getState().sendMessage('hello');

    const s = useChatStore.getState();
    expect(s.messages.filter((m) => m.role === 'assistant')).toHaveLength(0);
  });
});

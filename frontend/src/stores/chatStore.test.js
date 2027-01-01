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

  it('clearMessages drops thread-inherited agent/skills/instructions after viewing another conversation (C223/C224)', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve([]) }));
    useChatStore.setState({
      conversations: [
        {
          id: 219,
          title: 'Daily Briefing',
          agent_slug: 'daily-briefing',
          skill_slugs: ['view-authoring'],
          custom_instruction_slugs: ['concise'],
          mcp_server_slugs: ['sec'],
          model: 'openrouter/anthropic/claude-sonnet-4.6',
        },
      ],
    });
    await useChatStore.getState().selectConversation(219);
    expect(useChatStore.getState().selectedAgent).toBe('daily-briefing');

    useChatStore.getState().clearMessages();
    const s = useChatStore.getState();
    expect(s.selectedAgent).toBeNull();
    expect(s.selectedSkills).toEqual([]);
    expect(s.selectedInstructions).toEqual([]);
    expect(s.selectedMcpServers).toBeNull();
  });

  it('clearMessages restores an explicitly pinned composer agent after viewing another conversation', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve([]) }));
    useChatStore.getState().setSelectedAgent('macro-strategist', {
      slug: 'macro-strategist',
      default_skills: ['yield-curve-read'],
      default_custom_instructions: [],
    });
    useChatStore.setState({
      conversations: [
        { id: 219, title: 'Daily Briefing', agent_slug: 'daily-briefing', skill_slugs: ['view-authoring'] },
      ],
    });
    await useChatStore.getState().selectConversation(219);
    expect(useChatStore.getState().selectedAgent).toBe('daily-briefing');

    useChatStore.getState().clearMessages();
    const s = useChatStore.getState();
    expect(s.selectedAgent).toBe('macro-strategist');
    expect(s.selectedSkills).toEqual(['yield-curve-read']);
  });

  it('createConversation drops thread-inherited agent from a previously viewed conversation', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn((url, opts) => {
      if (opts?.method === 'POST') {
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ id: 225 }) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });
    useChatStore.setState({
      conversations: [
        { id: 219, title: 'Daily Briefing', agent_slug: 'daily-briefing', skill_slugs: ['view-authoring'] },
      ],
    });
    await useChatStore.getState().selectConversation(219);
    expect(useChatStore.getState().selectedAgent).toBe('daily-briefing');

    await useChatStore.getState().createConversation();
    const s = useChatStore.getState();
    expect(s.currentConversationId).toBe(225);
    expect(s.selectedAgent).toBeNull();
    expect(s.selectedSkills).toEqual([]);
  });

  it('pruneDeletedSkillForNextConversation preserves active conversation skills and updates defaults for next conversation', async () => {
    const { default: useChatStore } = await import('./chatStore');
    globalThis.fetch = vi.fn((url, opts) => {
      if (opts?.method === 'POST') {
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ id: 300 }) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    useChatStore.getState().setSelectedSkills(['yield-curve-read', 'research-stock']);
    useChatStore.setState({
      currentConversationId: 42,
      messages: [{ id: 1, role: 'user', content: 'hello' }],
    });

    useChatStore.getState().pruneDeletedSkillForNextConversation('yield-curve-read');

    // Active existing conversation keeps its bound skills untouched
    expect(useChatStore.getState().selectedSkills).toEqual([
      'yield-curve-read',
      'research-stock',
    ]);

    // Next conversation picks up the pruned default
    await useChatStore.getState().createConversation();
    expect(useChatStore.getState().selectedSkills).toEqual(['research-stock']);
  });

  it('stopStreaming aborts active fetch, marks running tools interrupted, and idles stream', async () => {
    const { default: useChatStore } = await import('./chatStore');
    let capturedSignal = null;
    const stream = controllableStream();
    globalThis.fetch = vi.fn((url, opts) => {
      if (String(url).includes('/send')) {
        capturedSignal = opts?.signal;
        return Promise.resolve(stream.res);
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    const sendPromise = useChatStore.getState().sendMessage('scan');
    await Promise.resolve();
    stream.push({ type: 'token', content: 'Working...' });
    stream.push({ type: 'tool_call', tool: 'get_market_internals', input: {}, tool_use_id: 't1' });
    await new Promise((r) => setTimeout(r, 0));

    useChatStore.getState().stopStreaming();
    stream.close();
    await sendPromise;

    expect(capturedSignal?.aborted).toBe(true);
    const s = useChatStore.getState();
    expect(s.isStreaming).toBe(false);
    expect(s.activeStream).toBeNull();
    const assistant = s.messages.find((m) => m.role === 'assistant');
    expect(assistant.status).toBe('incomplete');
    expect(assistant.reason).toBe('Stopped by user');
    expect(assistant.toolCalls[0].status).toBe('interrupted');
  });

  it('selectConversation aborts previous stream so stale done cannot hijack currentConversationId', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const stream = controllableStream();
    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/send')) return Promise.resolve(stream.res);
      if (String(url).includes('/messages')) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve([{ id: 9, role: 'user', content: 'other' }]) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    useChatStore.setState({
      conversations: [{ id: 2, title: 'Other', agent_slug: null, model: 'openrouter/anthropic/claude-sonnet-4.6' }],
    });
    const sendPromise = useChatStore.getState().sendMessage('first');
    await Promise.resolve();

    await useChatStore.getState().selectConversation(2);
    // Late events from the abandoned stream must be ignored
    stream.push({ type: 'error', message: 'stale error' });
    stream.push({ type: 'done', conversation_id: 1 });
    stream.close();
    await sendPromise;

    const s = useChatStore.getState();
    expect(s.currentConversationId).toBe(2);
    expect(s.messages.map((m) => m.content)).toEqual(['other']);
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
      pendingActions: [{ id: 42, action_type: 'watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) {
        return Promise.resolve(
          sseResponse([
            { type: 'action_executed', action_id: 42, action_type: 'watchlist' },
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
      pendingActions: [{ id: 9, action_type: 'watchlist' }],
      messages: [],
    });

    const seen = [];
    const handler = (e) => seen.push(e.detail);
    window.addEventListener(STATE_CHANGED_EVENT, handler);

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              { type: 'action_executed', action_id: 9, action_type: 'watchlist' },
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
      pendingActions: [{ id: 13, action_type: 'watchlist' }],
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
                action_type: 'watchlist',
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
      pendingActions: [{ id: 21, action_type: 'watchlist' }],
      messages: [{ id: 'a1', role: 'assistant', content: 'before' }],
      error: null,
    });

    useChatStore.getState()._applyStreamEvent({
      type: 'action_failed',
      action_id: 21,
      action_type: 'watchlist',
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

// A controllable fake SSE response whose reader emits queued chunks and only
// closes when we call `.close()`. Lets a test hold stream A open while stream B
// runs, reproducing the overlapping-stream race in #232.
function controllableStream() {
  const queue = [];
  let closed = false;
  let notify = null;
  const encoder = new TextEncoder();
  const push = (event) => {
    queue.push(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
    if (notify) { const n = notify; notify = null; n(); }
  };
  const close = () => {
    closed = true;
    if (notify) { const n = notify; notify = null; n(); }
  };
  const res = {
    ok: true,
    body: {
      getReader: () => ({
        read: () =>
          new Promise((resolve) => {
            const drain = () => {
              if (queue.length) return resolve({ done: false, value: queue.shift() });
              if (closed) return resolve({ done: true, value: undefined });
              notify = drain;
            };
            drain();
          }),
      }),
    },
  };
  return { res, push, close };
}

describe('chatStore stream isolation + serialization (#232)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('a finished stream A cannot idle the UI or hijack an active stream B', async () => {
    const { default: useChatStore } = await import('./chatStore');

    const a = controllableStream();
    const b = controllableStream();
    let call = 0;
    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/send')) {
        call += 1;
        return Promise.resolve(call === 1 ? a.res : b.res);
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    // Start stream A (owns the operation). Do not await — it stays open.
    const pA = useChatStore.getState().sendMessage('A');
    await Promise.resolve();
    a.push({ type: 'token', content: 'A1' });
    await new Promise((r) => setTimeout(r, 0));

    const midA = useChatStore.getState();
    const aBubbleId = midA.streamingMessageId;
    expect(aBubbleId).not.toBeNull();

    // A second send while A is active must be rejected/queued — no second POST,
    // no second bubble stealing the target.
    const pB = useChatStore.getState().sendMessage('B');
    await new Promise((r) => setTimeout(r, 0));
    const sendCalls = globalThis.fetch.mock.calls.filter((c) =>
      String(c[0]).includes('/send'),
    ).length;
    expect(sendCalls).toBe(1);

    // A finishes.
    a.push({ type: 'done', conversation_id: 1 });
    a.close();
    await pA;
    await pB;

    const s = useChatStore.getState();
    // A's done cleared its own stream; no leftover ghost target from B.
    expect(s.isStreaming).toBe(false);
    // Exactly one assistant bubble — A's — with A's token.
    const assistants = s.messages.filter((m) => m.role === 'assistant');
    expect(assistants).toHaveLength(1);
    expect(assistants[0].content).toBe('A1');
  });

  it('ignores stale done/token events from a non-owning stream', async () => {
    const { default: useChatStore } = await import('./chatStore');
    // Seed an owning stream B.
    const ownerId = 'owner-b';
    useChatStore.setState({
      activeStream: { id: ownerId, kind: 'send', actionId: null },
      isStreaming: true,
      streamingMessageId: 'bubble-b',
      messages: [{ id: 'bubble-b', role: 'assistant', content: 'B1', toolCalls: [] }],
    });

    // A stale 'done' from a different (older) stream must not clear B's target.
    useChatStore.getState()._applyStreamEvent({ type: 'done' }, 'stale-a');
    expect(useChatStore.getState().streamingMessageId).toBe('bubble-b');
    expect(useChatStore.getState().isStreaming).toBe(true);

    // A stale token must not spawn a new bubble.
    useChatStore.getState()._applyStreamEvent({ type: 'token', content: 'x' }, 'stale-a');
    const assistants = useChatStore
      .getState()
      .messages.filter((m) => m.role === 'assistant');
    expect(assistants).toHaveLength(1);
    expect(assistants[0].content).toBe('B1');

    // The owning stream's done closes its bubble (a follow-up turn opens a
    // fresh one). Full teardown of isStreaming is _endStream's job once the
    // response body closes, so it stays true here.
    useChatStore.getState()._applyStreamEvent({ type: 'done' }, ownerId);
    expect(useChatStore.getState().streamingMessageId).toBeNull();
    expect(useChatStore.getState().isStreaming).toBe(true);
  });
});

describe('chatStore per-action confirmation state (#232)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('double-clicking confirm on one action sends only one POST', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 42, action_type: 'create_watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              { type: 'action_executed', action_id: 42, action_type: 'create_watchlist' },
              { type: 'done', conversation_id: 7 },
            ]),
          )
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) }),
    );

    // Fire twice without awaiting the first — a double-click.
    const p1 = useChatStore.getState().confirmAction(42);
    const p2 = useChatStore.getState().confirmAction(42);
    await Promise.all([p1, p2]);

    const confirmCalls = globalThis.fetch.mock.calls.filter((c) =>
      String(c[0]).includes('/confirm/stream'),
    ).length;
    expect(confirmCalls).toBe(1);
  });

  it('confirming a second card while an operation is active is serialized (no second POST)', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [
        { id: 1, action_type: 'create_watchlist' },
        { id: 2, action_type: 'add_to_watchlist' },
      ],
      messages: [],
    });

    const a = controllableStream();
    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) return Promise.resolve(a.res);
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    const p1 = useChatStore.getState().confirmAction(1);
    await new Promise((r) => setTimeout(r, 0));
    // Second confirm while the first is still streaming: rejected/queued.
    const p2 = useChatStore.getState().confirmAction(2);
    await new Promise((r) => setTimeout(r, 0));

    const confirmCalls = globalThis.fetch.mock.calls.filter((c) =>
      String(c[0]).includes('/confirm/stream'),
    ).length;
    expect(confirmCalls).toBe(1);

    a.push({ type: 'done', conversation_id: 1 });
    a.close();
    await Promise.all([p1, p2]);
  });

  it('tracks per-action state and clears it after resolution', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [{ id: 9, action_type: 'create_watchlist' }],
      messages: [],
    });

    const a = controllableStream();
    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(a.res)
        : Promise.resolve({ ok: true, json: () => Promise.resolve([]) }),
    );

    const p = useChatStore.getState().confirmAction(9);
    await new Promise((r) => setTimeout(r, 0));
    expect(useChatStore.getState().actionStates[9]).toBe('confirming');

    a.push({ type: 'action_executed', action_id: 9, action_type: 'create_watchlist' });
    a.push({ type: 'done', conversation_id: 1 });
    a.close();
    await p;
    // Resolved actions leave no lingering in-flight state.
    expect(useChatStore.getState().actionStates[9]).toBeUndefined();
  });

  it('reconciles pending actions after stream completion', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.setState({
      pendingActions: [
        { id: 9, action_type: 'create_watchlist' },
        { id: 10, action_type: 'add_to_watchlist' },
      ],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) {
        return Promise.resolve(
          sseResponse([{ type: 'done', conversation_id: 1 }]),
        );
      }
      if (String(url).includes('/actions/pending')) {
        // Server authoritatively still has action 10 pending.
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve([{ id: 10, action_type: 'add_to_watchlist' }]),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    await useChatStore.getState().confirmAction(9);

    const ids = useChatStore.getState().pendingActions.map((a) => a.id);
    expect(ids).toEqual([10]);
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
      action_type: 'watchlist',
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
      pendingActions: [{ id: 5, action_type: 'watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) {
        return Promise.resolve({ ok: false, status: 500 });
      }
      // A failed confirm leaves the action pending server-side; reconciliation
      // refetches it, so the chip survives (GH #21 contract, via #232 reconcile).
      if (String(url).includes('/actions/pending')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve([{ id: 5, action_type: 'create_watchlist' }]),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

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
      pendingActions: [{ id: 6, action_type: 'watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes('/confirm/stream')) {
        return Promise.reject(new Error('network down'));
      }
      if (String(url).includes('/actions/pending')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve([{ id: 6, action_type: 'create_watchlist' }]),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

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
      pendingActions: [{ id: 8, action_type: 'watchlist' }],
      messages: [],
    });

    globalThis.fetch = vi.fn((url) =>
      String(url).includes('/confirm/stream')
        ? Promise.resolve(
            sseResponse([
              { type: 'action_executed', action_id: 8, action_type: 'watchlist' },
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

describe('chatStore tool_result matching (#309)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('attaches each result to its own call when one tool runs several times', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'tool_call', tool: 'stocks', input: { symbol: 'LQD' }, tool_use_id: 'a' });
    apply({ type: 'tool_call', tool: 'stocks', input: { symbol: 'QQQ' }, tool_use_id: 'b' });
    apply({ type: 'tool_result', tool: 'stocks', output: { symbol: 'LQD' }, tool_use_id: 'a' });
    apply({ type: 'tool_result', tool: 'stocks', output: { symbol: 'QQQ' }, tool_use_id: 'b' });
    const msg = useChatStore.getState().messages.at(-1);
    expect(msg.toolCalls.map((tc) => tc.output.symbol)).toEqual(['LQD', 'QQQ']);
    expect(msg.toolCalls.every((tc) => tc.status === 'done')).toBe(true);
  });

  it('falls back to the first running call by name when no id is sent', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'tool_call', tool: 'stocks', input: {} });
    apply({ type: 'tool_call', tool: 'stocks', input: {} });
    apply({ type: 'tool_result', tool: 'stocks', output: { n: 1 } });
    apply({ type: 'tool_result', tool: 'stocks', output: { n: 2 } });
    const msg = useChatStore.getState().messages.at(-1);
    expect(msg.toolCalls.map((tc) => tc.output.n)).toEqual([1, 2]);
  });
});

describe('chatStore live steps (#310)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('accumulates thinking on the streaming message', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'thinking', content: 'Weigh ' });
    apply({ type: 'thinking', content: 'spreads.' });
    expect(useChatStore.getState().messages.at(-1).thinking).toBe('Weigh spreads.');
  });

  it('shows a streaming tool call before its args finish, then promotes it', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'tool_call_start', tool: 'execute_python', tool_use_id: 't1' });
    let tc = useChatStore.getState().messages.at(-1).toolCalls;
    expect(tc).toHaveLength(1);
    expect(tc[0].status).toBe('streaming');

    apply({ type: 'tool_call_progress', tool: 'execute_python', tool_use_id: 't1', chars: 2048, lines: 42 });
    tc = useChatStore.getState().messages.at(-1).toolCalls;
    expect(tc[0].lines).toBe(42);

    apply({ type: 'tool_call', tool: 'execute_python', input: { code: 'x' }, tool_use_id: 't1' });
    tc = useChatStore.getState().messages.at(-1).toolCalls;
    expect(tc).toHaveLength(1); // same call, not a duplicate chip
    expect(tc[0].status).toBe('running');
    expect(tc[0].input).toEqual({ code: 'x' });
  });

  it('stamps lastEventAt on every event', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState()._applyStreamEvent({ type: 'thinking', content: 'x' });
    expect(useChatStore.getState().lastEventAt).toBeGreaterThan(0);
  });
});

describe('chatStore notices (#312)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('collects notices on the streaming message, one per tool', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    const n = { type: 'notice', kind: 'missing_config', tool: 'web_search', message: 'EXA_API_KEY not configured.' };
    apply(n);
    apply(n); // second failing call of the same tool — no duplicate banner
    const notices = useChatStore.getState().messages.at(-1).notices;
    expect(notices).toEqual([{ kind: 'missing_config', tool: 'web_search', message: 'EXA_API_KEY not configured.' }]);
  });
});

describe('chatStore subagent steps (#322)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('tracks each child on the running delegate_task call', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'tool_call', tool: 'delegate_task', input: {}, tool_use_id: 'd1' });
    apply({ type: 'subagent_step', child: 0, goal: 'spreads', status: 'started' });
    apply({ type: 'subagent_step', child: 1, goal: 'S&P', status: 'started' });
    apply({ type: 'subagent_step', child: 0, goal: 'spreads', status: 'tool', tool: 'stocks', ok: true });
    apply({ type: 'subagent_step', child: 1, goal: 'S&P', status: 'timed_out' });
    const tc = useChatStore.getState().messages.at(-1).toolCalls[0];
    expect(tc.subagents).toEqual([
      { goal: 'spreads', status: 'tool', tool: 'stocks', ok: true, steps: 1 },
      { goal: 'S&P', status: 'timed_out', tool: undefined, ok: undefined, steps: 0 },
    ]);
  });
});

describe('chatStore incomplete turns (#326)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('keeps the bubble and flags it when the turn stops early', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'token', content: '**Plan** ...' });
    apply({ type: 'incomplete', reason: 'timeout', content: '**Plan** ...' });
    const msg = useChatStore.getState().messages.at(-1);
    expect(msg.content).toBe('**Plan** ...');
    expect(msg.status).toBe('incomplete');
    expect(msg.reason).toBe('timeout');
  });
});

describe('chatStore turn errors are always visible (C190)', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('an error before any output still creates a flagged bubble with its message', async () => {
    const { default: useChatStore } = await import('./chatStore');
    useChatStore.getState()._applyStreamEvent({
      type: 'error',
      message: 'Your OpenRouter API key was rejected.',
      kind: 'auth/config',
      action: 'settings',
    });
    const msg = useChatStore.getState().messages.at(-1);
    expect(msg.role).toBe('assistant');
    expect(msg.status).toBe('incomplete');
    expect(msg.reason).toBe('Your OpenRouter API key was rejected.');
    expect(msg.action).toBe('settings');
  });
});

describe('chatStore verifier_retry clears unverified draft', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('clears draft tokens before repaired tokens stream in', async () => {
    const { default: useChatStore } = await import('./chatStore');
    const apply = useChatStore.getState()._applyStreamEvent;
    apply({ type: 'token', content: 'AAPL is $200.00.' });
    apply({ type: 'verifier_retry', checks_failed: ['provenance'] });
    apply({ type: 'token', content: 'AAPL trades at $187.25.' });
    apply({ type: 'done', content: 'AAPL trades at $187.25.' });
    const msg = useChatStore.getState().messages.at(-1);
    expect(msg.content).toBe('AAPL trades at $187.25.');
  });
});

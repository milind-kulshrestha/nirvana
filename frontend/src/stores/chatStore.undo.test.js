import { beforeEach, describe, expect, it } from 'vitest';

const storage = {};
Object.defineProperty(globalThis, 'localStorage', {
  value: {
    getItem: (key) => storage[key] ?? null,
    setItem: (key, value) => { storage[key] = String(value); },
    removeItem: (key) => { delete storage[key]; },
  },
  writable: true,
});

const { default: useChatStore } = await import('./chatStore');

const mutationMessage = () => ({
  id: 'assistant-1',
  role: 'assistant',
  content: '',
  toolCalls: [{ tool: 'watchlist', input: { operation: 'add' }, status: 'running' }],
});

describe('chatStore mutation block lifecycle', () => {
  beforeEach(() => {
    useChatStore.setState({
      messages: [mutationMessage()],
      pendingActions: [],
      streamingMessageId: 'assistant-1',
    });
  });

  it('links an Ask proposal and confirmed result to its mutation block', () => {
    useChatStore.getState()._applyStreamEvent({
      type: 'action_proposed',
      action_id: 44,
      action_type: 'watchlist',
      description: 'Add AAPL',
      payload: { operation: 'add' },
    });
    useChatStore.getState()._applyStreamEvent({
      type: 'action_executed',
      action_id: 44,
      action_type: 'watchlist',
      result: JSON.stringify({ message: 'Added AAPL to Tech' }),
      resources: ['watchlists'],
    });

    const toolCall = useChatStore.getState().messages[0].toolCalls[0];
    expect(toolCall.action_id).toBe(44);
    expect(toolCall.mutation_status).toBe('executed');
    expect(JSON.parse(toolCall.output).message).toBe('Added AAPL to Tech');
  });

  it('places a clear failed-undo report on the mutation block', () => {
    useChatStore.setState({
      messages: [{
        ...mutationMessage(),
        toolCalls: [{ tool: 'undo_last_action', input: {}, status: 'running' }],
      }],
    });
    useChatStore.getState()._applyStreamEvent({
      type: 'action_proposed',
      action_id: 45,
      action_type: 'undo_last_action',
      description: 'Undo',
      payload: {},
    });
    useChatStore.getState()._applyStreamEvent({
      type: 'action_failed',
      action_id: 45,
      action_type: 'undo_last_action',
      message: "Action type 'save_view' is not invertible.",
    });

    const toolCall = useChatStore.getState().messages[0].toolCalls[0];
    expect(toolCall.mutation_status).toBe('failed');
    expect(JSON.parse(toolCall.output).error).toContain('not invertible');
  });
});

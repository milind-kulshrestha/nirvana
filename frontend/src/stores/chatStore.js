import { create } from 'zustand';
import { API_BASE } from '../config';

// Lightweight cross-component refresh bus. Pages that fetch their own data
// (e.g. WatchlistsNew) listen for this and refetch when the agent mutates
// state out-of-band (confirmed pending actions). Detail carries the affected
// resource so listeners can scope their refresh.
export const STATE_CHANGED_EVENT = 'nirvana:state-changed';
export const emitStateChanged = (detail) => {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(STATE_CHANGED_EVENT, { detail }));
  }
};

// Fallback map from an executed action_type to the resource(s) a listener
// should refresh, used only when the backend event omits authoritative
// `resources` (older payloads). The backend now declares resources per tool
// (GH #22), so this keyword heuristic is a best-effort shim — an unmapped
// action returns [] (and warns) rather than a bogus token no page subscribes to.
const RESOURCE_FOR_ACTION = (actionType) => {
  if (!actionType) return [];
  const t = actionType.toLowerCase();
  if (t.includes('watchlist')) return ['watchlists'];
  if (t.includes('portfolio') || t.includes('holding')) return ['portfolio'];
  if (t.includes('research') || t.includes('artifact')) return ['research'];
  console.warn(
    `[chatStore] action_executed for '${actionType}' carries no resources and ` +
      `matches no keyword; skipping view refresh. Declare it in the backend ` +
      `TOOL_AFFECTED_RESOURCES map.`
  );
  return [];
};

// Resolve the resources to refresh for an executed action. Prefer the
// authoritative list the backend attaches to the event; fall back to the
// keyword heuristic only when it's absent.
const resourcesForEvent = (event) =>
  Array.isArray(event.resources)
    ? event.resources
    : RESOURCE_FOR_ACTION(event.action_type);

const updateMutationToolCall = (messages, event, updates, linkAction = false) => {
  for (let messageIndex = messages.length - 1; messageIndex >= 0; messageIndex -= 1) {
    const message = messages[messageIndex];
    const toolCalls = message.toolCalls || [];
    for (let callIndex = toolCalls.length - 1; callIndex >= 0; callIndex -= 1) {
      const toolCall = toolCalls[callIndex];
      const matches = linkAction
        ? toolCall.tool === event.action_type && toolCall.action_id == null
        : toolCall.action_id === event.action_id;
      if (!matches) continue;
      const nextCalls = [...toolCalls];
      nextCalls[callIndex] = { ...toolCall, ...updates };
      const nextMessages = [...messages];
      nextMessages[messageIndex] = { ...message, toolCalls: nextCalls };
      return nextMessages;
    }
  }
  return messages;
};

const readJSONArray = (key) => {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

const writeJSONArray = (key, value) => {
  if (Array.isArray(value) && value.length > 0) {
    localStorage.setItem(key, JSON.stringify(value));
  } else {
    localStorage.removeItem(key);
  }
};

const useChatStore = create((set, get) => ({
  // State
  conversations: [],
  currentConversationId: null,
  messages: [],
  isStreaming: false,
  // Id of the assistant bubble the current stream is writing into. Null until
  // the first content event (token/tool_call) lazily creates it, so a turn that
  // streams nothing never leaves an empty ghost bubble (GH #21).
  streamingMessageId: null,
  pendingActions: [],
  tokenUsage: null,
  error: null,
  selectedModel: localStorage.getItem('nirvana_selected_model') || 'anthropic/claude-sonnet-4-6',
  selectedAgent: localStorage.getItem('nirvana_selected_agent') || null,
  selectedSkills: readJSONArray('nirvana_selected_skills'),
  selectedInstructions: readJSONArray('nirvana_selected_instructions'),

  // Model selection
  setSelectedModel: (model) => {
    localStorage.setItem('nirvana_selected_model', model);
    set({ selectedModel: model });
  },

  // Agent selection (composition). null = no agent (plain LLM call).
  // When `agentRecord` is provided, also overwrites selectedSkills /
  // selectedInstructions with the agent's `default_*` lists (agent-suggests-
  // defaults — see plan §"Live Composition Model"). null clears both.
  setSelectedAgent: (slug, agentRecord = null) => {
    if (slug) localStorage.setItem('nirvana_selected_agent', slug);
    else localStorage.removeItem('nirvana_selected_agent');

    const updates = { selectedAgent: slug };
    if (slug && agentRecord) {
      const skills = Array.isArray(agentRecord.default_skills)
        ? agentRecord.default_skills
        : [];
      const instructions = Array.isArray(agentRecord.default_custom_instructions)
        ? agentRecord.default_custom_instructions
        : [];
      writeJSONArray('nirvana_selected_skills', skills);
      writeJSONArray('nirvana_selected_instructions', instructions);
      updates.selectedSkills = skills;
      updates.selectedInstructions = instructions;
    } else if (!slug) {
      writeJSONArray('nirvana_selected_skills', []);
      writeJSONArray('nirvana_selected_instructions', []);
      updates.selectedSkills = [];
      updates.selectedInstructions = [];
    }
    set(updates);
  },

  setSelectedSkills: (slugs) => {
    const value = Array.isArray(slugs) ? slugs : [];
    writeJSONArray('nirvana_selected_skills', value);
    set({ selectedSkills: value });
  },

  setSelectedInstructions: (slugs) => {
    const value = Array.isArray(slugs) ? slugs : [];
    writeJSONArray('nirvana_selected_instructions', value);
    set({ selectedInstructions: value });
  },

  // Conversations
  loadConversations: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/chat/conversations`, {
        credentials: 'include',
      });
      if (res.ok) {
        const data = await res.json();
        set({ conversations: data });
      }
    } catch (error) {
      console.error('Failed to load conversations:', error);
    }
  },

  createConversation: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/chat/conversations`, {
        method: 'POST',
        credentials: 'include',
      });
      if (res.ok) {
        const conv = await res.json();
        set({
          currentConversationId: conv.id,
          messages: [],
        });
        return conv;
      }
    } catch (error) {
      console.error('Failed to create conversation:', error);
    }
    return null;
  },

  selectConversation: async (conversationId) => {
    set({ currentConversationId: conversationId, messages: [] });
    // Seed composition chips from the conversation's stored values when present.
    const conv = get().conversations.find((c) => c.id === conversationId);
    if (conv) {
      if (conv.agent_slug !== undefined) set({ selectedAgent: conv.agent_slug });
      if (conv.model) set({ selectedModel: conv.model });
      if (Array.isArray(conv.skill_slugs)) {
        set({ selectedSkills: conv.skill_slugs });
      }
      if (Array.isArray(conv.custom_instruction_slugs)) {
        set({ selectedInstructions: conv.custom_instruction_slugs });
      }
    }
    try {
      const res = await fetch(
        `${API_BASE}/api/chat/conversations/${conversationId}/messages`,
        { credentials: 'include' }
      );
      if (res.ok) {
        const messages = await res.json();
        set({ messages });
      }
    } catch (error) {
      console.error('Failed to load messages:', error);
    }
  },

  deleteConversation: async (conversationId) => {
    try {
      await fetch(`${API_BASE}/api/chat/conversations/${conversationId}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      const { currentConversationId, conversations } = get();
      set({
        conversations: conversations.filter((c) => c.id !== conversationId),
        ...(currentConversationId === conversationId
          ? { currentConversationId: null, messages: [] }
          : {}),
      });
    } catch (error) {
      console.error('Failed to delete conversation:', error);
    }
  },

  // Send message with SSE streaming
  sendMessage: async (content, componentContext = null) => {
    const { currentConversationId } = get();

    // Add user message to UI immediately. Carry component context in
    // metadata so the canvas/chat views can render an attachment chip
    // alongside the user text (instead of dumping JSON inline).
    const userMessage = {
      id: Date.now(),
      role: 'user',
      content,
      created_at: new Date().toISOString(),
      metadata: componentContext?.data
        ? { component_context: componentContext.data }
        : null,
    };
    set((s) => ({
      messages: [...s.messages, userMessage],
      isStreaming: true,
      // The assistant bubble is created lazily on the first content event so a
      // turn that streams nothing leaves no empty bubble (GH #21).
      streamingMessageId: null,
      error: null,
    }));

    try {
      const res = await fetch(`${API_BASE}/api/chat/send`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          content,
          conversation_id: currentConversationId,
          component_context: componentContext,
          model: get().selectedModel,
          agent_slug: get().selectedAgent,
          skill_slugs: get().selectedSkills,
          custom_instruction_slugs: get().selectedInstructions,
        }),
      });

      if (!res.ok) {
        throw new Error(`Chat request failed: ${res.status}`);
      }

      await get()._consumeStream(res);
    } catch (error) {
      set({ error: error.message });
    } finally {
      set({ isStreaming: false });
      // Refresh conversations list
      get().loadConversations();
    }
  },

  // Read an SSE response body and apply each event to chat state. Shared by
  // sendMessage and the action-confirm resume path so both behave identically.
  _consumeStream: async (res) => {
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const data = line.slice(6).trim();
        if (!data) continue;

        try {
          const event = JSON.parse(data);
          get()._applyStreamEvent(event);
        } catch (e) {
          console.error('Failed to parse SSE event:', e);
        }
      }
    }
  },

  // Ensure the current stream has an assistant bubble to write into, creating
  // one lazily on the first content event. Returns its id. Keeping a single
  // bubble per stream (tracked by id, not list position) means an empty turn
  // never materializes a ghost bubble (GH #21).
  _ensureStreamingMessage: () => {
    const { streamingMessageId } = get();
    if (streamingMessageId != null) return streamingMessageId;
    const id = `assistant-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    set((s) => ({
      messages: [
        ...s.messages,
        {
          id,
          role: 'assistant',
          content: '',
          created_at: new Date().toISOString(),
          toolCalls: [],
        },
      ],
      streamingMessageId: id,
    }));
    return id;
  },

  _applyStreamEvent: (event) => {
    switch (event.type) {
      case 'token': {
        // Append token to the (lazily created) assistant bubble.
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id ? { ...m, content: m.content + event.content } : m
          ),
        }));
        break;
      }

      case 'tool_call': {
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id
              ? {
                  ...m,
                  toolCalls: [
                    ...(m.toolCalls || []),
                    { tool: event.tool, input: event.input, status: 'running' },
                  ],
                }
              : m
          ),
        }));
        break;
      }

      case 'tool_result': {
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id
              ? {
                  ...m,
                  toolCalls: (m.toolCalls || []).map((tc) =>
                    tc.tool === event.tool
                      ? {
                          ...tc,
                          output: event.output,
                          status: 'done',
                          render_hint: event.render_hint,
                        }
                      : tc
                  ),
                }
              : m
          ),
        }));
        break;
      }

      case 'action_proposed':
        set((s) => ({
          messages: updateMutationToolCall(
            s.messages,
            event,
            {
              action_id: event.action_id,
              mutation_status: 'pending_confirmation',
            },
            true,
          ),
          pendingActions: [
            ...s.pendingActions,
            {
              id: event.action_id,
              action_type: event.action_type,
              description: event.description,
              payload: event.payload,
            },
          ],
        }));
        break;

      case 'action_executed':
        // The confirmed mutation landed server-side. Drop the chip and tell
        // any data view (e.g. Watchlists) to refetch its now-stale state.
        set((s) => ({
          messages: updateMutationToolCall(s.messages, event, {
            mutation_status: 'executed',
            output: event.result,
            status: 'done',
          }),
          pendingActions: s.pendingActions.filter(
            (a) => a.id !== event.action_id
          ),
        }));
        emitStateChanged({
          actionType: event.action_type,
          resources: resourcesForEvent(event),
        });
        break;

      case 'action_failed':
        // The confirmed action's tool errored server-side (GH #28). Drop the
        // chip so the card can't hang, and append the error inline at the
        // failure point so it persists in the transcript on scroll/reload
        // rather than as the transient, overwritable banner (GH #60). The
        // agent's reactive continuation streams in as normal token/done events.
        set((s) => {
          const messages = updateMutationToolCall(s.messages, event, {
            mutation_status: 'failed',
            output: JSON.stringify({ error: event.message }),
            status: 'done',
          });
          return {
            pendingActions: s.pendingActions.filter(
              (a) => a.id !== event.action_id
            ),
            messages: [
              ...messages,
              {
                id: `action-failed-${event.action_id}-${Date.now()}`,
                role: 'error',
                content: event.message,
              },
            ],
          };
        });
        break;

      case 'done':
        if (event.conversation_id) {
          set({ currentConversationId: event.conversation_id });
        }
        if (event.usage) {
          set({ tokenUsage: event.usage });
        }
        set({ streamingMessageId: null });
        break;

      case 'error':
        set({ error: event.message });
        break;
    }
  },

  // Actions
  confirmAction: async (actionId) => {
    // Don't touch the chip up front: the `action_executed` event removes it once
    // the mutation actually lands server-side. If the request fails (transport,
    // non-OK, or executor error) the chip simply stays, so the user keeps an
    // affordance to retry or reject — no rollback bookkeeping needed (GH #21).
    // The assistant bubble is created lazily on the first streamed token, so a
    // failed or text-free continuation leaves no empty bubble.
    set({ isStreaming: true, streamingMessageId: null, error: null });

    try {
      const res = await fetch(
        `${API_BASE}/api/chat/actions/${actionId}/confirm/stream`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ model: get().selectedModel }),
        }
      );
      if (!res.ok) {
        throw new Error(`Confirm request failed: ${res.status}`);
      }
      await get()._consumeStream(res);
      return true;
    } catch (error) {
      console.error('Failed to confirm action:', error);
      set({ error: error.message });
      return false;
    } finally {
      set({ isStreaming: false, streamingMessageId: null });
      get().loadConversations();
    }
  },

  rejectAction: async (actionId) => {
    try {
      const res = await fetch(`${API_BASE}/api/chat/actions/${actionId}/reject`, {
        method: 'POST',
        credentials: 'include',
      });
      if (res.ok) {
        set((s) => ({
          pendingActions: s.pendingActions.filter((a) => a.id !== actionId),
        }));
        return true;
      }
    } catch (error) {
      console.error('Failed to reject action:', error);
    }
    return false;
  },

  // Clear
  clearError: () => set({ error: null }),

  // Drop the active conversation + visible state so the next send opens a
  // fresh thread. Used by sidebar "New chat" and by SendToAIButton.
  clearMessages: () => set({
    messages: [],
    currentConversationId: null,
    pendingActions: [],
    streamingMessageId: null,
    error: null,
  }),
}));

export default useChatStore;

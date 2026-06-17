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

// Map an executed action_type to the resource(s) a listener should refresh.
const RESOURCE_FOR_ACTION = (actionType) => {
  if (!actionType) return [];
  const t = actionType.toLowerCase();
  if (t.includes('watchlist')) return ['watchlists'];
  if (t.includes('portfolio') || t.includes('holding')) return ['portfolio'];
  if (t.includes('research') || t.includes('artifact')) return ['research'];
  return [actionType];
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
      error: null,
    }));

    // Create placeholder for assistant message
    const assistantMessage = {
      id: Date.now() + 1,
      role: 'assistant',
      content: '',
      created_at: new Date().toISOString(),
      toolCalls: [],
    };
    set((s) => ({
      messages: [...s.messages, assistantMessage],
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

  _applyStreamEvent: (event) => {
    const { messages } = get();
    const lastIdx = messages.length - 1;

    switch (event.type) {
      case 'token':
        // Append token to assistant message
        set({
          messages: messages.map((m, i) =>
            i === lastIdx ? { ...m, content: m.content + event.content } : m
          ),
        });
        break;

      case 'tool_call':
        set({
          messages: messages.map((m, i) =>
            i === lastIdx
              ? {
                  ...m,
                  toolCalls: [
                    ...(m.toolCalls || []),
                    { tool: event.tool, input: event.input, status: 'running' },
                  ],
                }
              : m
          ),
        });
        break;

      case 'tool_result':
        set({
          messages: messages.map((m, i) =>
            i === lastIdx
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
        });
        break;

      case 'action_proposed':
        set((s) => ({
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
          pendingActions: s.pendingActions.filter(
            (a) => a.id !== event.action_id
          ),
        }));
        emitStateChanged({
          actionType: event.action_type,
          resources: RESOURCE_FOR_ACTION(event.action_type),
        });
        break;

      case 'done':
        if (event.conversation_id) {
          set({ currentConversationId: event.conversation_id });
        }
        if (event.usage) {
          set({ tokenUsage: event.usage });
        }
        break;

      case 'error':
        set({ error: event.message });
        break;
    }
  },

  // Actions
  confirmAction: async (actionId) => {
    // Optimistically drop the chip; the resume stream re-confirms via
    // `action_executed`. Append a fresh assistant placeholder for the agent's
    // continuation so streamed tokens land in their own message bubble.
    const assistantMessage = {
      id: Date.now() + 1,
      role: 'assistant',
      content: '',
      created_at: new Date().toISOString(),
      toolCalls: [],
    };
    set((s) => ({
      pendingActions: s.pendingActions.filter((a) => a.id !== actionId),
      messages: [...s.messages, assistantMessage],
      isStreaming: true,
      error: null,
    }));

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
      set({ isStreaming: false });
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
    error: null,
  }),
}));

export default useChatStore;

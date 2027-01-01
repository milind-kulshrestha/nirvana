import { create } from 'zustand';
import { API_BASE } from '../config';
import useLayoutStore from './layoutStore';
import {
  applySubagentStep,
  consumeSseStream,
  matchToolCall,
  readJSONArray,
  resourcesForEvent,
  safeStorage,
  updateMutationToolCall,
  upsertToolCall,
  writeJSONArray,
} from './chatStreamHelpers';

// Lightweight cross-component refresh bus. Pages that fetch their own data
// (e.g. Watchlists) listen for this and refetch when the agent mutates
// state out-of-band (confirmed pending actions). Detail carries the affected
// resource so listeners can scope their refresh.
export const STATE_CHANGED_EVENT = 'nirvana:state-changed';
export const emitStateChanged = (detail) => {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent(STATE_CHANGED_EVENT, { detail }));
  }
};

const DEFAULT_MODEL_ID = 'openrouter/anthropic/claude-sonnet-4.6';

// Active SSE AbortController and conversation-selection sequence counter
// (kept outside Zustand state so non-serializable handles don't leak into snapshots).
let activeAbortController = null;
let selectConversationSeq = 0;

function abortActiveStream() {
  if (activeAbortController) {
    try {
      activeAbortController.abort();
    } catch {
      // ignore
    }
    activeAbortController = null;
  }
}

const defaultComposerComposition = () => ({
  selectedModel: safeStorage.getItem('nirvana_selected_model') || DEFAULT_MODEL_ID,
  selectedAgent: safeStorage.getItem('nirvana_selected_agent') || null,
  selectedSkills: readJSONArray('nirvana_selected_skills'),
  selectedInstructions: readJSONArray('nirvana_selected_instructions'),
  selectedMcpServers: null, // null = all enabled MCP servers; array = explicit per-thread scope
});

const useChatStore = create((set, get) => ({
  // State
  conversations: [],
  currentConversationId: null,
  messages: [],
  loadingMessages: false,
  // Derived from `activeStream` — kept in sync so existing consumers
  // (ComposeBar, CanvasStream, MessageBlock, MutationResult)
  // read one boolean. True while any conversation operation owns a stream.
  isStreaming: false,
  lastEventAt: null, // ms of the last stream event; drives the "still working" heartbeat
  // Id of the assistant bubble the current stream is writing into. Null until
  // the first content event (token/tool_call) lazily creates it, so a turn that
  // streams nothing never leaves an empty ghost bubble (GH #21).
  streamingMessageId: null,
  // The single in-flight operation for this conversation, or null when idle.
  // Shape: { id, kind: 'send'|'confirm', actionId }. We serialize: only one
  // operation may own a stream at a time, and only the owner may mutate
  // streamingMessageId / clear it on done (#232). `id` is a client request id;
  // every consumed event is tagged with the owning stream id so a finished
  // stream can't idle the UI or hijack a newer stream's bubble.
  activeStream: null,
  // Per-action resolution state: id -> 'confirming' | 'rejecting'. Absent =
  // idle. Drives immediate button disable + in-progress cue (#232).
  actionStates: {},
  pendingActions: [],
  tokenUsage: null,
  error: null,
  ...defaultComposerComposition(),
  composerDraft: '',

  setComposerDraft: (draft) => set({ composerDraft: draft }),

  // Model selection
  setSelectedModel: (model) => {
    safeStorage.setItem('nirvana_selected_model', model);
    set({ selectedModel: model });
  },

  // Agent selection (composition). null = no agent (plain LLM call).
  // When `agentRecord` is provided, also overwrites selectedSkills /
  // selectedInstructions with the agent's `default_*` lists (agent-suggests-
  // defaults — see plan §"Live Composition Model"). null clears both.
  setSelectedAgent: (slug, agentRecord = null) => {
    if (slug) safeStorage.setItem('nirvana_selected_agent', slug);
    else safeStorage.removeItem('nirvana_selected_agent');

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
      if (agentRecord.model) {
        updates.selectedModel = agentRecord.model;
      }
      if (
        Array.isArray(agentRecord.default_mcp_servers) &&
        agentRecord.default_mcp_servers.length > 0
      ) {
        updates.selectedMcpServers = agentRecord.default_mcp_servers;
      }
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

  // When a skill is deleted, remove it from saved defaults for future
  // conversations without mutating an active existing conversation.
  pruneDeletedSkillForNextConversation: (slug) => {
    const stored = readJSONArray('nirvana_selected_skills').filter((s) => s !== slug);
    writeJSONArray('nirvana_selected_skills', stored);
    const { currentConversationId, messages, selectedSkills } = get();
    const isExistingConversation =
      Boolean(currentConversationId) && messages.length > 0;
    if (!isExistingConversation && selectedSkills.includes(slug)) {
      set({ selectedSkills: selectedSkills.filter((s) => s !== slug) });
    }
  },

  setSelectedInstructions: (slugs) => {
    const value = Array.isArray(slugs) ? slugs : [];
    writeJSONArray('nirvana_selected_instructions', value);
    set({ selectedInstructions: value });
  },

  setSelectedMcpServers: (slugs) => {
    if (slugs === null || slugs === undefined) {
      set({ selectedMcpServers: null });
    } else {
      set({ selectedMcpServers: Array.isArray(slugs) ? slugs : [] });
    }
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
    abortActiveStream();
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
          pendingActions: [],
          tokenUsage: null,
          activeStream: null,
          isStreaming: false,
          streamingMessageId: null,
          error: null,
          ...defaultComposerComposition(),
        });
        useLayoutStore.getState().showDesk();
        return conv;
      }
    } catch (error) {
      console.error('Failed to create conversation:', error);
    }
    return null;
  },

  selectConversation: async (conversationId) => {
    abortActiveStream();
    const seq = ++selectConversationSeq;
    set({
      currentConversationId: conversationId,
      messages: [],
      loadingMessages: true,
      pendingActions: [],
      tokenUsage: null,
      activeStream: null,
      isStreaming: false,
      streamingMessageId: null,
      error: null,
    });
    useLayoutStore.getState().showThread();
    // Seed composition chips from the conversation's stored values when present.
    const conv = get().conversations.find((c) => c.id === conversationId);
    if (conv) {
      if (conv.agent_slug !== undefined) set({ selectedAgent: conv.agent_slug });
      set({
        selectedModel:
          conv.model || safeStorage.getItem('nirvana_selected_model') || DEFAULT_MODEL_ID,
      });
      if (Array.isArray(conv.skill_slugs)) {
        set({ selectedSkills: conv.skill_slugs });
      }
      if (Array.isArray(conv.custom_instruction_slugs)) {
        set({ selectedInstructions: conv.custom_instruction_slugs });
      }
      if (conv.mcp_server_slugs !== undefined) {
        set({
          selectedMcpServers: Array.isArray(conv.mcp_server_slugs)
            ? conv.mcp_server_slugs
            : null,
        });
      }
    }
    try {
      const res = await fetch(
        `${API_BASE}/api/chat/conversations/${conversationId}/messages`,
        { credentials: 'include' }
      );
      if (res.ok && seq === selectConversationSeq) {
        const messages = await res.json();
        set({ messages });
      }
    } catch (error) {
      console.error('Failed to load messages:', error);
    } finally {
      if (seq === selectConversationSeq) {
        set({ loadingMessages: false });
      }
    }
  },

  deleteConversation: async (conversationId) => {
    try {
      await fetch(`${API_BASE}/api/chat/conversations/${conversationId}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      const { currentConversationId, conversations } = get();
      const deletedActive = currentConversationId === conversationId;
      if (deletedActive) abortActiveStream();
      set({
        conversations: conversations.filter((c) => c.id !== conversationId),
        ...(deletedActive
          ? {
              currentConversationId: null,
              messages: [],
              pendingActions: [],
              tokenUsage: null,
              activeStream: null,
              isStreaming: false,
              streamingMessageId: null,
              error: null,
              ...defaultComposerComposition(),
            }
          : {}),
      });
      if (deletedActive) {
        useLayoutStore.getState().showDesk();
      }
    } catch (error) {
      console.error('Failed to delete conversation:', error);
    }
  },

  stopStreaming: () => {
    const { activeStream, streamingMessageId } = get();
    if (!activeStream) return;
    abortActiveStream();
    set((s) => ({
      activeStream: null,
      isStreaming: false,
      streamingMessageId: null,
      messages: streamingMessageId
        ? s.messages.map((m) =>
            m.id === streamingMessageId
              ? {
                  ...m,
                  status: m.status || 'incomplete',
                  reason: m.reason || 'Stopped by user',
                  toolCalls: (m.toolCalls || []).map((tc) =>
                    tc.status === 'running' || tc.status === 'streaming'
                      ? { ...tc, status: 'interrupted' }
                      : tc
                  ),
                }
              : m
          )
        : s.messages,
    }));
  },

  // Send message with SSE streaming
  sendMessage: async (content, componentContext = null) => {
    const { currentConversationId, activeStream } = get();

    // Serialize: never start a second operation while one owns the stream.
    // An overlapping send would race the shared streaming state (#232).
    if (activeStream) return;

    useLayoutStore.getState().showThread();

    const streamId = `send-${Date.now()}-${Math.random().toString(36).slice(2)}`;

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
      activeStream: { id: streamId, kind: 'send', actionId: null },
      isStreaming: true,
      lastEventAt: Date.now(),
      // The assistant bubble is created lazily on the first content event so a
      // turn that streams nothing leaves no empty bubble (GH #21).
      streamingMessageId: null,
      error: null,
    }));

    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    activeAbortController = controller;

    try {
      const res = await fetch(`${API_BASE}/api/chat/send`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        ...(controller ? { signal: controller.signal } : {}),
        body: JSON.stringify({
          content,
          conversation_id: currentConversationId,
          component_context: componentContext,
          model: get().selectedModel,
          agent_slug: get().selectedAgent,
          skill_slugs: get().selectedSkills,
          custom_instruction_slugs: get().selectedInstructions,
          ...(Array.isArray(get().selectedMcpServers)
            ? { mcp_server_slugs: get().selectedMcpServers }
            : {}),
        }),
      });

      if (!res.ok) {
        throw new Error(`Chat request failed: ${res.status}`);
      }

      await get()._consumeStream(res, streamId);
    } catch (error) {
      if (error?.name !== 'AbortError' && get()._ownsStream(streamId)) {
        set({ error: error.message });
      }
    } finally {
      if (activeAbortController === controller) {
        activeAbortController = null;
      }
      // Only the owning stream tears down shared state (#232).
      get()._endStream(streamId);
      // Refresh conversations list
      get().loadConversations();
    }
  },

  // Read an SSE response body and apply each event to chat state. Shared by
  // sendMessage and the action-confirm resume path so both behave identically.
  // `streamId` tags every event with its owning operation so a finished stream
  // can't clobber a newer one's state (#232).
  _consumeStream: async (res, streamId) => {
    await consumeSseStream(res, (event) => get()._applyStreamEvent(event, streamId));
  },

  // True when the given stream still owns the active operation. Stale streams
  // (an older request whose finally fires late, or events arriving after a
  // newer op took over) fail this and are ignored for state ownership (#232).
  _ownsStream: (streamId) => get().activeStream?.id === streamId,

  // Tear down shared streaming state — but only if `streamId` still owns it.
  // A late finally from a superseded stream must not idle a live one (#232).
  // Also closes any tool cards left stuck in `running`/`streaming` after a
  // premature SSE EOF.
  _endStream: (streamId) => {
    if (!get()._ownsStream(streamId)) return;
    const { streamingMessageId } = get();
    set((s) => ({
      activeStream: null,
      isStreaming: false,
      streamingMessageId: null,
      messages: streamingMessageId
        ? s.messages.map((m) =>
            m.id === streamingMessageId &&
            (m.toolCalls || []).some(
              (tc) => tc.status === 'running' || tc.status === 'streaming'
            )
              ? {
                  ...m,
                  status: m.status || 'incomplete',
                  reason: m.reason || 'Stream closed before completion',
                  toolCalls: m.toolCalls.map((tc) =>
                    tc.status === 'running' || tc.status === 'streaming'
                      ? { ...tc, status: 'interrupted' }
                      : tc
                  ),
                }
              : m
          )
        : s.messages,
    }));
  },

  // Re-fetch the server's authoritative pending list and replace the local
  // one. Called after an operation completes or the transport fails, so the
  // UI can't drift from the backend on duplicate/stale actions (#232).
  _reconcilePendingActions: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/chat/actions/pending`, {
        credentials: 'include',
      });
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data)) set({ pendingActions: data });
    } catch (error) {
      console.error('Failed to reconcile pending actions:', error);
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

  _applyStreamEvent: (event, streamId) => {
    // Content/lifecycle events only apply if their stream still owns the
    // operation. A stale token would spawn a ghost bubble; a stale done would
    // idle a live stream and clear its target (#232). action_* events are keyed
    // by action_id (not the bubble) and serialization guarantees one owner, so
    // they apply unconditionally — this keeps _applyStreamEvent unit-testable
    // for action events without seeding an activeStream.
    const contentEvent =
      event.type === 'token' ||
      event.type === 'thinking' ||
      event.type === 'tool_call_start' ||
      event.type === 'tool_call_progress' ||
      event.type === 'tool_call' ||
      event.type === 'tool_result' ||
      event.type === 'notice' ||
      event.type === 'verifier_retry' ||
      event.type === 'verifier_disclosure' ||
      event.type === 'subagent_step' ||
      event.type === 'incomplete' ||
      event.type === 'malformed' ||
      event.type === 'error' ||
      event.type === 'done';
    if (streamId !== undefined && contentEvent && !get()._ownsStream(streamId)) {
      return;
    }
    // Heartbeat source: the canvas shows "still working" when this goes stale.
    set({ lastEventAt: Date.now() });
    switch (event.type) {
      case 'thinking': {
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id ? { ...m, thinking: (m.thinking || '') + event.content } : m
          ),
        }));
        break;
      }

      case 'subagent_step': {
        // Live child progress for the running delegate_task chip (#322).
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id ? { ...m, toolCalls: applySubagentStep(m.toolCalls || [], event) } : m
          ),
        }));
        break;
      }

      case 'notice': {
        // A tool failed for missing config (API key) — tell the user, once per
        // tool per message (#312).
        const id = get()._ensureStreamingMessage();
        const notice = { kind: event.kind, tool: event.tool, message: event.message };
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id && !(m.notices || []).some((n) => n.kind === notice.kind && n.tool === notice.tool)
              ? { ...m, notices: [...(m.notices || []), notice] }
              : m
          ),
        }));
        break;
      }

      case 'tool_call_start': {
        // Args are still streaming (can take a minute for code) — show the call
        // now so the screen is never blank (#310).
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id
              ? {
                  ...m,
                  toolCalls: [
                    ...(m.toolCalls || []),
                    { tool: event.tool, tool_use_id: event.tool_use_id, status: 'streaming' },
                  ],
                }
              : m
          ),
        }));
        break;
      }

      case 'tool_call_progress': {
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id
              ? {
                  ...m,
                  toolCalls: (m.toolCalls || []).map((tc) =>
                    tc.tool_use_id === event.tool_use_id
                      ? { ...tc, chars: event.chars, lines: event.lines }
                      : tc
                  ),
                }
              : m
          ),
        }));
        break;
      }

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
                  toolCalls: upsertToolCall(m.toolCalls || [], {
                    tool: event.tool,
                    input: event.input,
                    tool_use_id: event.tool_use_id,
                    activity_text: event.activity_text,
                    status: 'running',
                  }),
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
                  toolCalls: (m.toolCalls || []).map((tc, i, all) =>
                    i === matchToolCall(all, event)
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
        // Owner-only (gated above): close the current bubble so a follow-up
        // turn in the same stream starts a fresh one. Full teardown of
        // activeStream/isStreaming happens in _endStream once the body closes.
        set({ streamingMessageId: null });
        break;

      case 'verifier_retry': {
        // The harness withheld a draft that failed numeric verification and is
        // running a 1-shot in-turn repair; clear the draft text so the final
        // verified answer doesn't duplicate it.
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id ? { ...m, content: '' } : m
          ),
        }));
        break;
      }

      case 'verifier_disclosure': {
        // Attach structured provenance metadata to the last assistant message so
        // MessageBlock can tag unverified figures inline and show a compact pill.
        const { messages: msgs } = get();
        const lastAssistant = [...msgs].reverse().find((m) => m.role === 'assistant');
        if (lastAssistant) {
          set((s) => ({
            messages: s.messages.map((m) =>
              m.id === lastAssistant.id
                ? {
                    ...m,
                    verifierDisclosure: {
                      checks_failed: event.checks_failed,
                      disclosure: event.disclosure,
                      repaired: event.repaired,
                      total_claims: event.total_claims,
                      verified_count: event.verified_count,
                      unverified_count: event.unverified_count,
                      stale_count: event.stale_count,
                      unverified: event.unverified,
                      stale: event.stale,
                    },
                  }
                : m
            ),
          }));
        }
        break;
      }

      case 'incomplete':
      case 'malformed':
      case 'error': {
        // The turn stopped early (timeout, cut-off, bad tool args, provider
        // error). Keep what was already shown and flag it (#326) — the server
        // saves it the same way, so a reload shows the same thing.
        // Always lands in the transcript — even when nothing streamed yet (a
        // rejected key fails instantly) — because the canvas has no other
        // error surface (C190). Plain-language text comes from the server.
        const reason = event.message || event.reason || event.type;
        const id = get()._ensureStreamingMessage();
        set((s) => ({
          messages: s.messages.map((m) =>
            m.id === id
              ? { ...m, status: 'incomplete', reason, action: event.action || null }
              : m
          ),
        }));
        break;
      }
    }
  },

  // Actions
  confirmAction: async (actionId) => {
    const { activeStream, actionStates } = get();
    // Serialize + de-dupe: reject if any operation owns the stream (another
    // send/confirm in flight) or this action is already resolving. This kills
    // double-click double-POSTs and concurrent-card confirmations (#232).
    if (activeStream || actionStates[actionId]) return false;

    // Don't touch the chip up front: the `action_executed` event removes it once
    // the mutation actually lands server-side. If the request fails (transport,
    // non-OK, or executor error) the chip simply stays, so the user keeps an
    // affordance to retry or reject — no rollback bookkeeping needed (GH #21).
    // The assistant bubble is created lazily on the first streamed token, so a
    // failed or text-free continuation leaves no empty bubble.
    const streamId = `confirm-${actionId}-${Date.now()}`;
    set((s) => ({
      activeStream: { id: streamId, kind: 'confirm', actionId },
      actionStates: { ...s.actionStates, [actionId]: 'confirming' },
      isStreaming: true,
      lastEventAt: Date.now(),
      streamingMessageId: null,
      error: null,
    }));

    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    activeAbortController = controller;

    try {
      const res = await fetch(
        `${API_BASE}/api/chat/actions/${actionId}/confirm/stream`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          ...(controller ? { signal: controller.signal } : {}),
          body: JSON.stringify({ model: get().selectedModel }),
        }
      );
      if (!res.ok) {
        throw new Error(`Confirm request failed: ${res.status}`);
      }
      await get()._consumeStream(res, streamId);
      return true;
    } catch (error) {
      if (error?.name !== 'AbortError') {
        console.error('Failed to confirm action:', error);
        if (get()._ownsStream(streamId)) {
          set({ error: error.message });
        }
      }
      return false;
    } finally {
      if (activeAbortController === controller) {
        activeAbortController = null;
      }
      get()._endStream(streamId);
      set((s) => {
        const next = { ...s.actionStates };
        delete next[actionId];
        return { actionStates: next };
      });
      // Reconcile against the server so a duplicate/stale chip can't linger and
      // become independently clickable (#232).
      await get()._reconcilePendingActions();
      get().loadConversations();
    }
  },

  rejectAction: async (actionId) => {
    // De-dupe: one rejection per action at a time.
    if (get().actionStates[actionId]) return false;
    set((s) => ({
      actionStates: { ...s.actionStates, [actionId]: 'rejecting' },
    }));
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
    } finally {
      set((s) => {
        const next = { ...s.actionStates };
        delete next[actionId];
        return { actionStates: next };
      });
    }
    return false;
  },

  // Clear
  clearError: () => set({ error: null }),

  // Drop the active conversation + visible state so the next send opens a
  // fresh thread. Used by sidebar "New thread" and by SendToAIButton.
  clearMessages: () => {
    abortActiveStream();
    useLayoutStore.getState().showDesk();
    set({
      messages: [],
      currentConversationId: null,
      loadingMessages: false,
      pendingActions: [],
      tokenUsage: null,
      activeStream: null,
      actionStates: {},
      isStreaming: false,
      streamingMessageId: null,
      error: null,
      ...defaultComposerComposition(),
    });
  },
}));

export default useChatStore;

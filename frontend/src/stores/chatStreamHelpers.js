/**
 * Pure SSE stream parsing, tool-call reducers, and localStorage helpers
 * extracted from chatStore.js to keep store actions focused on state flow.
 */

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

export const resourcesForEvent = (event) =>
  Array.isArray(event.resources)
    ? event.resources
    : RESOURCE_FOR_ACTION(event.action_type);

export const updateMutationToolCall = (messages, event, updates, linkAction = false) => {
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

export const safeStorage = {
  getItem: (key) => {
    try {
      return typeof localStorage !== 'undefined' && typeof localStorage.getItem === 'function'
        ? localStorage.getItem(key)
        : null;
    } catch {
      return null;
    }
  },
  setItem: (key, value) => {
    try {
      if (typeof localStorage !== 'undefined' && typeof localStorage.setItem === 'function') {
        localStorage.setItem(key, value);
      }
    } catch {
      // ignore
    }
  },
  removeItem: (key) => {
    try {
      if (typeof localStorage !== 'undefined' && typeof localStorage.removeItem === 'function') {
        localStorage.removeItem(key);
      }
    } catch {
      // ignore
    }
  },
};

export const readJSONArray = (key) => {
  try {
    const raw = safeStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

export const writeJSONArray = (key, value) => {
  if (Array.isArray(value) && value.length > 0) {
    safeStorage.setItem(key, JSON.stringify(value));
  } else {
    safeStorage.removeItem(key);
  }
};

export function matchToolCall(toolCalls, event) {
  if (event.tool_use_id) {
    const i = toolCalls.findIndex((tc) => tc.tool_use_id === event.tool_use_id);
    if (i !== -1) return i;
  }
  return toolCalls.findIndex((tc) => tc.tool === event.tool && tc.status === 'running');
}

export function upsertToolCall(toolCalls, call) {
  const i = call.tool_use_id
    ? toolCalls.findIndex((tc) => tc.tool_use_id === call.tool_use_id)
    : -1;
  if (i === -1) return [...toolCalls, call];
  return toolCalls.map((tc, j) => (j === i ? { ...tc, ...call } : tc));
}

export function applySubagentStep(toolCalls, event) {
  let i = -1;
  toolCalls.forEach((tc, j) => {
    if (tc.tool === 'delegate_task') i = j;
  });
  if (i === -1) return toolCalls;
  return toolCalls.map((tc, j) => {
    if (j !== i) return tc;
    const subagents = [...(tc.subagents || [])];
    const prev = subagents[event.child] || { steps: 0 };
    subagents[event.child] = {
      goal: event.goal,
      status: event.status,
      tool: event.tool,
      ok: event.ok,
      steps: prev.steps + (event.status === 'tool' ? 1 : 0),
    };
    return { ...tc, subagents };
  });
}

export async function consumeSseStream(res, onEvent) {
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
        onEvent(JSON.parse(data));
      } catch (e) {
        console.error('Failed to parse SSE event:', e);
      }
    }
  }
}

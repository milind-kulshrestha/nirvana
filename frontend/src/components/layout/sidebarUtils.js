// Pure helpers for the LeftSidebar conversation list (time grouping, preview
// snippets, ticker extraction). Kept separate from the component so they can be
// unit-tested without rendering. See sidebarUtils.test.js.

export const GROUP_KEYS = ['today', 'week', 'earlier'];

export const GROUP_LABELS = {
  today: 'Today',
  week: 'This week',
  earlier: 'Earlier',
};

export const COLLAPSED_GROUP_LIMIT = 3;

// Bucket a conversation's updated_at into one of GROUP_KEYS relative to `now`.
// `now` is injectable so tests are deterministic; defaults to the current time.
export function classifyTimestamp(isoString, now = new Date()) {
  if (!isoString) return 'earlier';
  const updated = new Date(isoString);
  if (Number.isNaN(updated.getTime())) return 'earlier';
  const sameDay = updated.toDateString() === now.toDateString();
  if (sameDay) return 'today';
  const diffDays = (now.getTime() - updated.getTime()) / (1000 * 60 * 60 * 24);
  if (diffDays <= 7) return 'week';
  return 'earlier';
}

// Short, human-friendly "x ago" label. `now` injectable for tests.
export function formatRelativeTime(isoString, now = Date.now()) {
  if (!isoString) return '';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '';
  const diffMinutes = Math.round((now - date.getTime()) / 60000);
  if (diffMinutes < 1) return 'Just now';
  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  const diffHours = Math.round(diffMinutes / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.round(diffHours / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString();
}

const TICKER_REGEX = /\b[A-Z]{1,5}\b/g;

// Best-effort ticker pulled from a conversation title; longest all-caps run wins.
export function extractTicker(title) {
  if (!title) return null;
  const matches = title.match(TICKER_REGEX);
  if (!matches || matches.length === 0) return null;
  const sorted = [...matches].sort((a, b) => b.length - a.length);
  return sorted[0];
}

// Compact preview from the last few messages of a conversation.
export function buildPreviewSnippet(messages = []) {
  if (!messages.length) return 'No activity yet.';
  const last = messages.slice(-3).reverse();
  const concatenated = last
    .map((m) => `${m.role === 'assistant' ? 'Assistant' : 'You'} · ${m.content}`.trim())
    .join('\n');
  if (concatenated.length <= 260) return concatenated;
  return `${concatenated.slice(0, 257)}…`;
}

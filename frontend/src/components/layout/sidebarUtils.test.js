import { describe, it, expect } from 'vitest';
import {
  GROUP_KEYS,
  classifyTimestamp,
  formatRelativeTime,
  extractTicker,
  buildPreviewSnippet,
} from './sidebarUtils';

const NOW = new Date('2026-06-28T12:00:00Z');
const DAY = 24 * 60 * 60 * 1000;
// Derive fixtures as deltas from NOW so the local-date comparison in
// classifyTimestamp is deterministic regardless of the runner's timezone.
const agoIso = (ms) => new Date(NOW.getTime() - ms).toISOString();

describe('classifyTimestamp', () => {
  it('buckets same-day timestamps as today', () => {
    expect(classifyTimestamp(NOW.toISOString(), NOW)).toBe('today');
  });

  it('buckets within the last week as week', () => {
    expect(classifyTimestamp(agoIso(3 * DAY), NOW)).toBe('week');
  });

  it('buckets older than a week as earlier', () => {
    expect(classifyTimestamp(agoIso(30 * DAY), NOW)).toBe('earlier');
  });

  it('defaults to earlier for missing or invalid input', () => {
    expect(classifyTimestamp(null, NOW)).toBe('earlier');
    expect(classifyTimestamp('not-a-date', NOW)).toBe('earlier');
  });

  it('only ever returns a known group key', () => {
    expect(GROUP_KEYS).toContain(classifyTimestamp(agoIso(3 * DAY), NOW));
  });
});

describe('formatRelativeTime', () => {
  const now = NOW.getTime();

  it('returns Just now for sub-minute deltas', () => {
    expect(formatRelativeTime('2026-06-28T11:59:50Z', now)).toBe('Just now');
  });

  it('returns minutes for sub-hour deltas', () => {
    expect(formatRelativeTime('2026-06-28T11:30:00Z', now)).toBe('30m ago');
  });

  it('returns hours for sub-day deltas', () => {
    expect(formatRelativeTime('2026-06-28T09:00:00Z', now)).toBe('3h ago');
  });

  it('returns days within a week', () => {
    expect(formatRelativeTime('2026-06-26T12:00:00Z', now)).toBe('2d ago');
  });

  it('returns empty string for missing or invalid input', () => {
    expect(formatRelativeTime(null, now)).toBe('');
    expect(formatRelativeTime('not-a-date', now)).toBe('');
  });
});

describe('extractTicker', () => {
  it('pulls the longest all-caps run from a title', () => {
    expect(extractTicker('NVDA Q3 earnings review')).toBe('NVDA');
  });

  it('prefers the longest candidate when several exist', () => {
    expect(extractTicker('Compare AMD vs AAPL')).toBe('AAPL');
  });

  it('returns null when no ticker-like token exists', () => {
    expect(extractTicker('quick question about taxes')).toBeNull();
  });

  it('returns null for empty input', () => {
    expect(extractTicker('')).toBeNull();
    expect(extractTicker(null)).toBeNull();
  });
});

describe('buildPreviewSnippet', () => {
  it('returns a placeholder when there are no messages', () => {
    expect(buildPreviewSnippet([])).toBe('No activity yet.');
  });

  it('labels roles and shows the most recent message first', () => {
    const snippet = buildPreviewSnippet([
      { role: 'user', content: 'first' },
      { role: 'assistant', content: 'second' },
    ]);
    expect(snippet.split('\n')[0]).toBe('Assistant · second');
    expect(snippet).toContain('You · first');
  });

  it('caps long previews with an ellipsis', () => {
    const snippet = buildPreviewSnippet([
      { role: 'assistant', content: 'x'.repeat(400) },
    ]);
    expect(snippet.length).toBeLessThanOrEqual(260);
    expect(snippet.endsWith('…')).toBe(true);
  });
});

import { describe, it, expect } from 'vitest';
import { isPinnedToBottom } from './scroll';

// P3 (#114, item 1): the agent canvas only follows the stream when the reader is
// already parked at the bottom. "Pinned" = scrollTop within 40px of the max.
const el = (scrollTop, scrollHeight, clientHeight) => ({ scrollTop, scrollHeight, clientHeight });

describe('isPinnedToBottom', () => {
  it('is true at the exact bottom', () => {
    expect(isPinnedToBottom(el(800, 1000, 200))).toBe(true);
  });
  it('is true within the 40px threshold', () => {
    expect(isPinnedToBottom(el(765, 1000, 200))).toBe(true); // 35px from bottom
  });
  it('is false past the threshold (reader scrolled up)', () => {
    expect(isPinnedToBottom(el(500, 1000, 200))).toBe(false); // 300px from bottom
  });
  it('is true when content fits (no scroll)', () => {
    expect(isPinnedToBottom(el(0, 200, 200))).toBe(true);
  });
  it('is false for a null element', () => {
    expect(isPinnedToBottom(null)).toBe(false);
  });
});

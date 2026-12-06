import { describe, it, expect } from 'vitest';
import { idleSeconds } from './streamIdle';

describe('idleSeconds (#310)', () => {
  it('stays hidden while events keep flowing', () => {
    expect(idleSeconds(10_500, 10_000)).toBeNull();
  });
  it('counts seconds once the stream goes quiet', () => {
    expect(idleSeconds(71_000, 10_000)).toBe(61);
  });
  it('is hidden without a stream start', () => {
    expect(idleSeconds(5_000, null)).toBeNull();
  });
});

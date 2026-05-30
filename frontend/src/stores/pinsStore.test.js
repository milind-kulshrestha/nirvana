import { describe, it, expect, beforeEach, vi } from 'vitest';

const store = {};
const localStorageMock = {
  getItem: (k) => store[k] ?? null,
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
Object.defineProperty(globalThis, 'localStorage', { value: localStorageMock, writable: true });

const KEY = 'nirvana_pinned';

describe('pinsStore', () => {
  beforeEach(() => {
    Object.keys(store).forEach((k) => delete store[k]);
    vi.resetModules();
  });

  it('initial state is empty', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    const s = usePinsStore.getState();
    expect(s.threadIds).toEqual([]);
    expect(s.files).toEqual([]);
  });

  it('hydrates from localStorage on import', async () => {
    store[KEY] = JSON.stringify({
      threadIds: [3, 7],
      files: [{ kind: 'agents', slug: 'macro-strategist' }],
    });
    const { default: usePinsStore } = await import('./pinsStore');
    const s = usePinsStore.getState();
    expect(s.threadIds).toEqual([3, 7]);
    expect(s.files).toEqual([{ kind: 'agents', slug: 'macro-strategist' }]);
  });

  it('ignores malformed localStorage payloads', async () => {
    store[KEY] = '{ not valid json';
    const { default: usePinsStore } = await import('./pinsStore');
    const s = usePinsStore.getState();
    expect(s.threadIds).toEqual([]);
    expect(s.files).toEqual([]);
  });

  it('pinThread appends and persists; double-pin is a no-op', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    usePinsStore.getState().pinThread(5);
    usePinsStore.getState().pinThread(9);
    usePinsStore.getState().pinThread(5);
    expect(usePinsStore.getState().threadIds).toEqual([5, 9]);
    expect(JSON.parse(store[KEY]).threadIds).toEqual([5, 9]);
  });

  it('unpinThread removes and persists', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    usePinsStore.getState().pinThread(5);
    usePinsStore.getState().pinThread(9);
    usePinsStore.getState().unpinThread(5);
    expect(usePinsStore.getState().threadIds).toEqual([9]);
    expect(JSON.parse(store[KEY]).threadIds).toEqual([9]);
  });

  it('pinFile / unpinFile / dedupe by (kind, slug)', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    const { pinFile, unpinFile } = usePinsStore.getState();
    pinFile('agents', 'a');
    pinFile('skills', 'a');
    pinFile('agents', 'a');
    expect(usePinsStore.getState().files).toEqual([
      { kind: 'agents', slug: 'a' },
      { kind: 'skills', slug: 'a' },
    ]);
    unpinFile('agents', 'a');
    expect(usePinsStore.getState().files).toEqual([{ kind: 'skills', slug: 'a' }]);
  });

  it('isThreadPinned / isFilePinned read live state', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    expect(usePinsStore.getState().isThreadPinned(5)).toBe(false);
    usePinsStore.getState().pinThread(5);
    expect(usePinsStore.getState().isThreadPinned(5)).toBe(true);
    expect(usePinsStore.getState().isFilePinned('agents', 'x')).toBe(false);
    usePinsStore.getState().pinFile('agents', 'x');
    expect(usePinsStore.getState().isFilePinned('agents', 'x')).toBe(true);
  });

  it('empty state clears the localStorage key', async () => {
    const { default: usePinsStore } = await import('./pinsStore');
    usePinsStore.getState().pinThread(1);
    expect(store[KEY]).toBeDefined();
    usePinsStore.getState().unpinThread(1);
    expect(store[KEY]).toBeUndefined();
  });
});

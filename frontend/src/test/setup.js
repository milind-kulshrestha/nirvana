// Global Vitest setup.
//
// happy-dom exposes a `localStorage` object whose methods aren't callable in
// this environment, so any module that reads localStorage at import time
// (e.g. chatStore, themeStore) throws on load inside component tests. Install
// a working in-memory localStorage when the current one is missing or its
// methods aren't functions. Tests that need their own mock (see
// stores/chatStore.test.js) can still override this with Object.defineProperty.
if (typeof globalThis.localStorage?.getItem !== 'function') {
  const store = new Map();
  const memoryStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
    clear: () => store.clear(),
    key: (i) => Array.from(store.keys())[i] ?? null,
    get length() {
      return store.size;
    },
  };
  Object.defineProperty(globalThis, 'localStorage', {
    value: memoryStorage,
    writable: true,
    configurable: true,
  });
}

import { create } from 'zustand';

const KEY = 'nirvana_pinned';

const hydrate = () => {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { threadIds: [], files: [] };
    const parsed = JSON.parse(raw);
    return {
      threadIds: Array.isArray(parsed.threadIds) ? parsed.threadIds : [],
      files: Array.isArray(parsed.files) ? parsed.files : [],
    };
  } catch {
    return { threadIds: [], files: [] };
  }
};

const persist = (threadIds, files) => {
  if (threadIds.length === 0 && files.length === 0) {
    localStorage.removeItem(KEY);
    return;
  }
  localStorage.setItem(KEY, JSON.stringify({ threadIds, files }));
};

const fileEq = (a, b) => a.kind === b.kind && a.slug === b.slug;

const initial = hydrate();

const usePinsStore = create((set, get) => ({
  threadIds: initial.threadIds,
  files: initial.files,

  pinThread: (id) => {
    const { threadIds, files } = get();
    if (threadIds.includes(id)) return;
    const next = [...threadIds, id];
    persist(next, files);
    set({ threadIds: next });
  },

  unpinThread: (id) => {
    const { threadIds, files } = get();
    if (!threadIds.includes(id)) return;
    const next = threadIds.filter((t) => t !== id);
    persist(next, files);
    set({ threadIds: next });
  },

  pinFile: (kind, slug) => {
    const { threadIds, files } = get();
    const entry = { kind, slug };
    if (files.some((f) => fileEq(f, entry))) return;
    const next = [...files, entry];
    persist(threadIds, next);
    set({ files: next });
  },

  unpinFile: (kind, slug) => {
    const { threadIds, files } = get();
    const entry = { kind, slug };
    const next = files.filter((f) => !fileEq(f, entry));
    if (next.length === files.length) return;
    persist(threadIds, next);
    set({ files: next });
  },

  isThreadPinned: (id) => get().threadIds.includes(id),
  isFilePinned: (kind, slug) =>
    get().files.some((f) => f.kind === kind && f.slug === slug),
}));

export default usePinsStore;

import { create } from 'zustand';
import { API_BASE } from '../config';

const KINDS = ['agents', 'skills', 'custom-instructions', 'mcp-servers'];

const useFilesStore = create((set, get) => ({
  agents: [],
  skills: [],
  'custom-instructions': [],
  'mcp-servers': [],
  loading: {},
  errors: {},

  loadKind: async (kind) => {
    if (!KINDS.includes(kind)) return;
    set((s) => ({ loading: { ...s.loading, [kind]: true } }));
    try {
      const res = await fetch(`${API_BASE}/api/files/${kind}`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      set((s) => ({
        [kind]: Array.isArray(data) ? data : [],
        loading: { ...s.loading, [kind]: false },
        errors: { ...s.errors, [kind]: null },
      }));
    } catch (err) {
      set((s) => ({
        loading: { ...s.loading, [kind]: false },
        errors: { ...s.errors, [kind]: err.message },
      }));
    }
  },

  loadAll: async () => {
    await Promise.all(KINDS.map((k) => get().loadKind(k)));
  },
}));

export default useFilesStore;

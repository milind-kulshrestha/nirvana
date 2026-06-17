import { create } from 'zustand';
import { API_BASE } from '../config';

const KINDS = [
  'agents',
  'skills',
  'custom-instructions',
  'mcp-servers',
  'research',
  'views',
];

const EMPTY_EDITOR = {
  kind: null,
  slug: null,
  loaded: '', // last text known to be on disk
  draft: '', // current editor buffer
  loading: false,
  saving: false,
  error: null,
};

// Starter scaffolds for "New …" — each must satisfy the loader's required
// frontmatter / JSON shape so the very first save succeeds without edits.
const STARTER_TEMPLATES = {
  agents: (slug) =>
    `---\nname: ${slug}\ndescription: Describe what this agent is for.\n---\nYou are a helpful assistant. Replace this with the agent's system prompt.\n`,
  skills: (slug) =>
    `---\nname: ${slug}\ndescription: Describe what this skill does.\n---\nWorkflow steps the agent should follow when this skill is invoked.\n`,
  'custom-instructions': (slug) =>
    `---\nname: ${slug}\ndescription: Describe when to apply this instruction.\n---\nAlways respond concisely.\n`,
  'mcp-servers': (slug) =>
    JSON.stringify(
      {
        name: slug,
        description: 'Describe what this MCP server provides.',
        transport: 'stdio',
        command: 'uvx',
        args: [],
        env: {},
      },
      null,
      2,
    ) + '\n',
  // Research slugs must equal symbol_to_slug(symbol) — derive the symbol from
  // the slug so the first save passes the backend's agreement check.
  research: (slug) =>
    `---\nsymbol: ${slug.toUpperCase()}\nconviction: none\ntags: []\nmetrics: []\n---\n## Investment Thesis\n\nWrite the thesis here.\n`,
  views: (slug) =>
    JSON.stringify(
      {
        schema_version: 1,
        title: slug,
        blocks: [{ kind: 'markdown', content: '## New view\n\nEdit me.' }],
      },
      null,
      2,
    ) + '\n',
};

const starterFor = (kind, slug) =>
  STARTER_TEMPLATES[kind] ? STARTER_TEMPLATES[kind](slug) : '';

const useFilesStore = create((set, get) => ({
  agents: [],
  skills: [],
  'custom-instructions': [],
  'mcp-servers': [],
  research: [],
  views: [],
  loading: {},
  errors: {},

  // --- Monaco editor buffer (Phase 6) ---------------------------------------
  editor: { ...EMPTY_EDITOR },

  isDirty: () => {
    const e = get().editor;
    return e.draft !== e.loaded;
  },

  openFile: async (kind, slug) => {
    if (!KINDS.includes(kind)) return;
    // Idempotent re-entry: if we already have this exact file open, don't
    // refetch — that would silently drop the user's dirty buffer when a
    // route re-mounts (e.g. after a cancelled nav).
    const current = get().editor;
    if (current.kind === kind && current.slug === slug && !current.error) return;

    set({ editor: { ...EMPTY_EDITOR, kind, slug, loading: true } });
    try {
      const res = await fetch(`${API_BASE}/api/files/${kind}/${slug}/raw`, {
        credentials: 'include',
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      const text = data.text ?? '';
      set({
        editor: { ...EMPTY_EDITOR, kind, slug, loaded: text, draft: text },
      });
    } catch (err) {
      set((s) => ({ editor: { ...s.editor, loading: false, error: err.message } }));
    }
  },

  setDraft: (text) => {
    set((s) => ({ editor: { ...s.editor, draft: text, error: null } }));
  },

  saveFile: async () => {
    const { kind, slug, draft } = get().editor;
    if (!kind || !slug) return false;
    set((s) => ({ editor: { ...s.editor, saving: true, error: null } }));
    try {
      const res = await fetch(`${API_BASE}/api/files/${kind}/${slug}/raw`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: draft }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      const saved = data.text ?? draft;
      set((s) => ({ editor: { ...s.editor, loaded: saved, saving: false } }));
      // Metadata (name/description) may have changed — refresh the sidebar list.
      get().loadKind(kind);
      return true;
    } catch (err) {
      set((s) => ({ editor: { ...s.editor, saving: false, error: err.message } }));
      return false;
    }
  },

  closeEditor: () => {
    // Preserve a dirty buffer across route changes so unsaved edits aren't
    // silently dropped when the user navigates away and comes back. Only
    // clear when the buffer matches what's on disk.
    const e = get().editor;
    if (e.draft === e.loaded) {
      set({ editor: { ...EMPTY_EDITOR } });
    }
  },

  discardChanges: () => {
    set((s) => ({ editor: { ...s.editor, draft: s.editor.loaded, error: null } }));
  },

  // --- File CRUD (Phase 6 sidebar context menu) ----------------------------

  createFile: async (kind, slug, text) => {
    if (!KINDS.includes(kind)) throw new Error(`unknown kind ${kind}`);
    const body = text ?? starterFor(kind, slug);
    const res = await fetch(`${API_BASE}/api/files/${kind}/${slug}/raw`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: body }),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `HTTP ${res.status}`);
    }
    await get().loadKind(kind);
    return body;
  },

  duplicateFile: async (kind, srcSlug, newSlug) => {
    const readRes = await fetch(
      `${API_BASE}/api/files/${kind}/${srcSlug}/raw`,
      { credentials: 'include' },
    );
    if (!readRes.ok) {
      const detail = await readRes.json().catch(() => ({}));
      throw new Error(detail.detail || `HTTP ${readRes.status}`);
    }
    const data = await readRes.json();
    await get().createFile(kind, newSlug, data.text ?? '');
  },

  renameFile: async (kind, oldSlug, newSlug) => {
    if (oldSlug === newSlug) return;
    // Non-atomic, single-user: read → create new → delete old. If create
    // succeeds but delete fails, both files exist and the caller sees the
    // error — preferable to losing the file with a fancier transaction.
    const readRes = await fetch(
      `${API_BASE}/api/files/${kind}/${oldSlug}/raw`,
      { credentials: 'include' },
    );
    if (!readRes.ok) {
      const detail = await readRes.json().catch(() => ({}));
      throw new Error(detail.detail || `HTTP ${readRes.status}`);
    }
    const data = await readRes.json();
    await get().createFile(kind, newSlug, data.text ?? '');
    await get().deleteFile(kind, oldSlug);
  },

  deleteFile: async (kind, slug) => {
    const res = await fetch(`${API_BASE}/api/files/${kind}/${slug}`, {
      method: 'DELETE',
      credentials: 'include',
    });
    if (!res.ok && res.status !== 204) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `HTTP ${res.status}`);
    }
    // If the deleted file is the one currently open, clear the editor.
    const e = get().editor;
    if (e.kind === kind && e.slug === slug) {
      set({ editor: { ...EMPTY_EDITOR } });
    }
    await get().loadKind(kind);
  },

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

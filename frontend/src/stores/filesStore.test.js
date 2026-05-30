import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';

// Each test imports a fresh module so the singleton store resets.
async function freshStore() {
  vi.resetModules();
  const mod = await import('./filesStore');
  return mod.default;
}

const RAW = '---\nname: Macro\ndescription: d\n---\nbody\n';

describe('filesStore editor buffer', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('initial editor state is empty and clean', async () => {
    const useFilesStore = await freshStore();
    const e = useFilesStore.getState().editor;
    expect(e.kind).toBeNull();
    expect(e.slug).toBeNull();
    expect(e.draft).toBe('');
    expect(useFilesStore.getState().isDirty()).toBe(false);
  });

  it('openFile fetches raw text and seeds a clean buffer', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ kind: 'agents', slug: 'macro', text: RAW }) });
    const useFilesStore = await freshStore();

    await useFilesStore.getState().openFile('agents', 'macro');

    const e = useFilesStore.getState().editor;
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/files/agents/macro/raw'),
      expect.objectContaining({ credentials: 'include' }),
    );
    expect(e.kind).toBe('agents');
    expect(e.slug).toBe('macro');
    expect(e.loaded).toBe(RAW);
    expect(e.draft).toBe(RAW);
    expect(useFilesStore.getState().isDirty()).toBe(false);
  });

  it('setDraft marks the buffer dirty without touching loaded', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');

    useFilesStore.getState().setDraft(RAW + 'more');

    expect(useFilesStore.getState().isDirty()).toBe(true);
    expect(useFilesStore.getState().editor.loaded).toBe(RAW);
  });

  it('saveFile PUTs the draft and clears dirty on success', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) })       // openFile
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW + 'x' }) }) // PUT /raw
      .mockResolvedValueOnce({ ok: true, json: async () => [] });                   // loadKind refresh
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');
    useFilesStore.getState().setDraft(RAW + 'x');

    const ok = await useFilesStore.getState().saveFile();

    expect(ok).toBe(true);
    const putCall = fetch.mock.calls.find((c) => c[1]?.method === 'PUT');
    expect(putCall[0]).toContain('/api/files/agents/macro/raw');
    expect(JSON.parse(putCall[1].body)).toEqual({ text: RAW + 'x' });
    expect(useFilesStore.getState().isDirty()).toBe(false);
  });

  it('saveFile surfaces a validation error and stays dirty', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) })
      .mockResolvedValueOnce({ ok: false, status: 422, json: async () => ({ detail: 'bad frontmatter' }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');
    useFilesStore.getState().setDraft('broken');

    const ok = await useFilesStore.getState().saveFile();

    expect(ok).toBe(false);
    expect(useFilesStore.getState().editor.error).toContain('bad frontmatter');
    expect(useFilesStore.getState().isDirty()).toBe(true);
  });

  it('openFile records an error when the read fails', async () => {
    fetch.mockResolvedValueOnce({ ok: false, status: 404, json: async () => ({ detail: 'not found' }) });
    const useFilesStore = await freshStore();

    await useFilesStore.getState().openFile('agents', 'ghost');

    expect(useFilesStore.getState().editor.error).toBeTruthy();
  });

  it('closeEditor preserves a dirty buffer (so route changes do not drop edits)', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');
    useFilesStore.getState().setDraft('dirty');

    useFilesStore.getState().closeEditor();

    const e = useFilesStore.getState().editor;
    expect(e.kind).toBe('agents');
    expect(e.draft).toBe('dirty');
    expect(useFilesStore.getState().isDirty()).toBe(true);
  });

  it('closeEditor clears the buffer when the file is clean', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');

    useFilesStore.getState().closeEditor();

    expect(useFilesStore.getState().editor.kind).toBeNull();
  });

  it('openFile is idempotent when the same file is already open', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');
    useFilesStore.getState().setDraft(RAW + 'tweaks');

    await useFilesStore.getState().openFile('agents', 'macro');

    expect(fetch).toHaveBeenCalledTimes(1); // no re-fetch
    expect(useFilesStore.getState().editor.draft).toBe(RAW + 'tweaks');
  });

  it('discardChanges resets the draft to the loaded text', async () => {
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) });
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');
    useFilesStore.getState().setDraft('mess');

    useFilesStore.getState().discardChanges();

    expect(useFilesStore.getState().editor.draft).toBe(RAW);
    expect(useFilesStore.getState().isDirty()).toBe(false);
  });
});

describe('filesStore CRUD actions', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('createFile POSTs the starter template for agents and refreshes the list', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, status: 201, json: async () => ({ text: 'whatever' }) })
      .mockResolvedValueOnce({ ok: true, json: async () => [{ slug: 'new-bot' }] });
    const useFilesStore = await freshStore();

    await useFilesStore.getState().createFile('agents', 'new-bot');

    const postCall = fetch.mock.calls.find((c) => c[1]?.method === 'POST');
    expect(postCall[0]).toContain('/api/files/agents/new-bot/raw');
    const body = JSON.parse(postCall[1].body);
    expect(body.text).toContain('---');
    expect(body.text).toContain('name: new-bot');
    expect(useFilesStore.getState().agents).toEqual([{ slug: 'new-bot' }]);
  });

  it('createFile surfaces a 409 conflict', async () => {
    fetch.mockResolvedValueOnce({ ok: false, status: 409, json: async () => ({ detail: 'already exists' }) });
    const useFilesStore = await freshStore();

    await expect(
      useFilesStore.getState().createFile('agents', 'dup'),
    ).rejects.toThrow(/already exists/);
  });

  it('duplicateFile reads source then POSTs to the new slug', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) })             // GET source raw
      .mockResolvedValueOnce({ ok: true, status: 201, json: async () => ({ text: RAW }) }) // POST new raw
      .mockResolvedValueOnce({ ok: true, json: async () => [] });                          // list refresh
    const useFilesStore = await freshStore();

    await useFilesStore.getState().duplicateFile('agents', 'macro', 'macro-copy');

    const postCall = fetch.mock.calls.find((c) => c[1]?.method === 'POST');
    expect(postCall[0]).toContain('/api/files/agents/macro-copy/raw');
    expect(JSON.parse(postCall[1].body)).toEqual({ text: RAW });
  });

  it('renameFile creates the new slug then deletes the old', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) })             // GET old raw
      .mockResolvedValueOnce({ ok: true, status: 201, json: async () => ({ text: RAW }) }) // POST new
      .mockResolvedValueOnce({ ok: true, json: async () => [] })                           // list refresh post-create
      .mockResolvedValueOnce({ ok: true, status: 204, json: async () => ({}) })            // DELETE old
      .mockResolvedValueOnce({ ok: true, json: async () => [] });                          // list refresh post-delete
    const useFilesStore = await freshStore();

    await useFilesStore.getState().renameFile('agents', 'macro', 'macro-v2');

    const methods = fetch.mock.calls.map((c) => c[1]?.method || 'GET');
    expect(methods).toEqual(['GET', 'POST', 'GET', 'DELETE', 'GET']);
    const deleteCall = fetch.mock.calls.find((c) => c[1]?.method === 'DELETE');
    expect(deleteCall[0]).toContain('/api/files/agents/macro');
  });

  it('renameFile no-ops when old and new slug match', async () => {
    const useFilesStore = await freshStore();
    await useFilesStore.getState().renameFile('agents', 'macro', 'macro');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('deleteFile DELETEs and refreshes the list', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, status: 204, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, json: async () => [] });
    const useFilesStore = await freshStore();

    await useFilesStore.getState().deleteFile('agents', 'macro');

    const deleteCall = fetch.mock.calls.find((c) => c[1]?.method === 'DELETE');
    expect(deleteCall[0]).toContain('/api/files/agents/macro');
  });

  it('deleteFile clears the editor if the deleted file is open', async () => {
    fetch
      .mockResolvedValueOnce({ ok: true, json: async () => ({ text: RAW }) })          // openFile
      .mockResolvedValueOnce({ ok: true, status: 204, json: async () => ({}) })        // DELETE
      .mockResolvedValueOnce({ ok: true, json: async () => [] });                       // list refresh
    const useFilesStore = await freshStore();
    await useFilesStore.getState().openFile('agents', 'macro');

    await useFilesStore.getState().deleteFile('agents', 'macro');

    expect(useFilesStore.getState().editor.kind).toBeNull();
  });
});

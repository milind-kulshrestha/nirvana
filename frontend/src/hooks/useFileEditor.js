import { useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import useFilesStore from '../stores/filesStore';

/**
 * Binds the `/files/:kind/:slug` route to the filesStore editor buffer.
 *
 * Responsibilities (Phase 6):
 * - Load the file's raw text when the route target changes.
 * - Guard file-to-file switches when the buffer is dirty (window.confirm).
 *   File-to-non-file navigation can't be canceled cleanly under BrowserRouter,
 *   so the store preserves dirty buffers across route changes — leaving and
 *   returning to the same file restores the edits in flight.
 * - Cmd/Ctrl+S saves the dirty buffer.
 * - Warn before a full page unload while edits are unsaved.
 *
 * Returns the live editor buffer plus the handful of actions the view needs.
 */
export default function useFileEditor() {
  const { kind, slug } = useParams();
  const navigate = useNavigate();
  const editor = useFilesStore((s) => s.editor);
  const dirty = useFilesStore((s) => s.isDirty());
  const openFile = useFilesStore((s) => s.openFile);
  const setDraft = useFilesStore((s) => s.setDraft);
  const saveFile = useFilesStore((s) => s.saveFile);
  const closeEditor = useFilesStore((s) => s.closeEditor);

  useEffect(() => {
    if (!kind || !slug) return undefined;
    // Switching between two files while the current buffer is dirty: confirm
    // before stomping it. On cancel, route back to the dirty file.
    const e = useFilesStore.getState().editor;
    const switching =
      e.kind && (e.kind !== kind || e.slug !== slug) && e.draft !== e.loaded;
    if (switching) {
      const ok = window.confirm(
        `Discard unsaved changes to ${e.kind}/${e.slug}?`,
      );
      if (!ok) {
        navigate(`/files/${e.kind}/${e.slug}`, { replace: true });
        return undefined;
      }
    }
    openFile(kind, slug);
    return () => closeEditor();
  }, [kind, slug, openFile, closeEditor, navigate]);

  const save = useCallback(() => {
    if (!dirty) return Promise.resolve(true);
    return saveFile();
  }, [dirty, saveFile]);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        save();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [save]);

  useEffect(() => {
    if (!dirty) return undefined;
    const onBeforeUnload = (e) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  return { kind, slug, editor, dirty, setDraft, save };
}

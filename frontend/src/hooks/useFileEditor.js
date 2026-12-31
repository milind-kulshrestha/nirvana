import { useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import useFilesStore from '../stores/filesStore';

/**
 * Binds `/files/:kind/:slug` and `/files/skills/:slug/file/*` routes to the
 * filesStore editor buffer.
 */
export default function useFileEditor() {
  const params = useParams();
  const subpath = params['*'] || null;
  const kind = params.kind || (subpath ? 'skills' : undefined);
  const slug = params.slug;

  const navigate = useNavigate();
  const editor = useFilesStore((s) => s.editor);
  const dirty = useFilesStore((s) => s.isDirty());
  const openFile = useFilesStore((s) => s.openFile);
  const setDraft = useFilesStore((s) => s.setDraft);
  const saveFile = useFilesStore((s) => s.saveFile);
  const closeEditor = useFilesStore((s) => s.closeEditor);
  const resetConfigFile = useFilesStore((s) => s.resetConfigFile);

  useEffect(() => {
    if (!kind || !slug) return undefined;
    const e = useFilesStore.getState().editor;
    const switching =
      e.kind &&
      (e.kind !== kind || e.slug !== slug || (e.subpath || null) !== subpath) &&
      e.draft !== e.loaded;
    if (switching) {
      const prevLabel = e.subpath ? `${e.kind}/${e.slug}/${e.subpath}` : `${e.kind}/${e.slug}`;
      const ok = window.confirm(`Discard unsaved changes to ${prevLabel}?`);
      if (!ok) {
        const prevPath = e.subpath
          ? `/files/skills/${e.slug}/file/${e.subpath}`
          : `/files/${e.kind}/${e.slug}`;
        navigate(prevPath, { replace: true });
        return undefined;
      }
    }
    openFile(kind, slug, subpath);
    return () => closeEditor();
  }, [kind, slug, subpath, openFile, closeEditor, navigate]);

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

  return { kind, slug, subpath, editor, dirty, setDraft, save, resetConfigFile };
}

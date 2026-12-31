import { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Save,
  Loader2,
  AlertCircle,
  FileText,
  ExternalLink,
  Trash2,
  RotateCcw,
  Code2,
  SlidersHorizontal,
} from 'lucide-react';
import useFileEditor from '../../hooks/useFileEditor';
import useFilesStore from '../../stores/filesStore';
import useChatStore from '../../stores/chatStore';
import usePinsStore from '../../stores/pinsStore';
import DeleteImpactDialog from './DeleteImpactDialog';
import VisualConfigEditor, { hasVisualEditor } from './VisualConfigEditors';

// Monaco is heavy — only pulled in once raw code view is actually opened.
const MonacoEditor = lazy(() => import('@monaco-editor/react'));

const LANGUAGE_BY_KIND = {
  agents: 'markdown',
  skills: 'markdown',
  'custom-instructions': 'markdown',
  'mcp-servers': 'json',
  research: 'markdown',
  views: 'json',
  config: 'json',
};

function languageFor(kind, slug, subpath) {
  if (subpath) {
    const lower = subpath.toLowerCase();
    if (lower.endsWith('.py')) return 'python';
    if (lower.endsWith('.json')) return 'json';
    if (lower.endsWith('.sh')) return 'shell';
    if (lower.endsWith('.yaml') || lower.endsWith('.yml')) return 'yaml';
    if (lower.endsWith('.md')) return 'markdown';
    return 'plaintext';
  }
  if (kind === 'config' && slug === 'heartbeat') return 'markdown';
  return LANGUAGE_BY_KIND[kind] || 'plaintext';
}

function resolveTheme() {
  if (
    typeof document !== 'undefined' &&
    document.documentElement.classList.contains('dark')
  ) {
    return 'vs-dark';
  }
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'vs-dark'
      : 'light';
  }
  return 'vs-dark';
}

export default function FileEditor() {
  const { kind, slug, subpath, editor, dirty, setDraft, save, resetConfigFile } =
    useFileEditor();
  const deleteFile = useFilesStore((s) => s.deleteFile);
  const deleteSkillSubfile = useFilesStore((s) => s.deleteSkillSubfile);
  const loadKind = useFilesStore((s) => s.loadKind);
  const navigate = useNavigate();

  const visualSupported = !subpath && hasVisualEditor(kind, slug);
  const [mode, setMode] = useState(visualSupported ? 'visual' : 'raw');
  const [deleteOpen, setDeleteOpen] = useState(false);

  useEffect(() => {
    setMode(!subpath && hasVisualEditor(kind, slug) ? 'visual' : 'raw');
  }, [kind, slug, subpath]);

  const language = languageFor(kind, slug, subpath);
  const theme = useMemo(() => resolveTheme(), []);

  const isConfig = kind === 'config';
  const isLibrary = !isConfig && Boolean(kind);

  const handleDeleteConfirm = async () => {
    if (!kind || !slug) return;
    await deleteFile(kind, slug);
    usePinsStore.getState().unpinFile(kind, slug);
    const chat = useChatStore.getState();
    if (kind === 'agents' && chat.selectedAgent === slug) {
      chat.setSelectedAgent(null);
    } else if (kind === 'skills' && chat.selectedSkills.includes(slug)) {
      chat.setSelectedSkills(chat.selectedSkills.filter((s) => s !== slug));
    } else if (
      kind === 'custom-instructions' &&
      chat.selectedInstructions.includes(slug)
    ) {
      chat.setSelectedInstructions(
        chat.selectedInstructions.filter((s) => s !== slug),
      );
    } else if (
      kind === 'mcp-servers' &&
      Array.isArray(chat.selectedMcpServers) &&
      chat.selectedMcpServers.includes(slug)
    ) {
      chat.setSelectedMcpServers(
        chat.selectedMcpServers.filter((s) => s !== slug),
      );
    }
    if (kind !== 'agents') loadKind('agents');
    if (kind !== 'views') loadKind('views');
    navigate('/', { replace: true });
  };

  const handleDeleteSubfile = async () => {
    if (!subpath || !slug) return;
    if (!window.confirm(`Delete skills/${slug}/${subpath}?`)) return;
    await deleteSkillSubfile(slug, subpath);
    navigate(`/files/skills/${slug}`, { replace: true });
  };

  const handleResetConfig = async () => {
    if (!slug) return;
    if (
      !window.confirm(
        `Reset ${slug} back to defaults? (Your saved API keys will not be cleared.)`,
      )
    ) {
      return;
    }
    await resetConfigFile(slug);
  };

  const breadcrumb = subpath
    ? `~/.nirvana/skills/${slug}/${subpath}`
    : `~/.nirvana/${kind}/${slug}`;

  return (
    <div className="flex h-full flex-col bg-background">
      {/* Header: breadcrumb · dirty dot · mode toggle · actions */}
      <div className="flex items-center gap-2 h-12 px-4 border-b border-border shrink-0">
        <FileText
          className="h-4 w-4 text-muted-foreground shrink-0"
          strokeWidth={1.75}
        />
        <span
          className="text-xs font-mono text-foreground truncate"
          title={breadcrumb}
        >
          {breadcrumb}
        </span>
        {dirty && (
          <span
            className="h-2 w-2 rounded-full bg-amber-500 shrink-0"
            title="Unsaved changes"
          />
        )}
        <div className="flex-1" />

        {editor.error && (
          <span
            className="flex items-center gap-1 text-xs text-destructive max-w-[32%] truncate"
            title={editor.error}
          >
            <AlertCircle className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            {editor.error}
          </span>
        )}

        {visualSupported && (
          <div className="inline-flex items-center rounded-md border border-border bg-muted/40 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setMode('visual')}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded transition-colors ${
                mode === 'visual'
                  ? 'bg-background text-foreground shadow-sm font-medium'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <SlidersHorizontal className="h-3 w-3" />
              Visual
            </button>
            <button
              type="button"
              onClick={() => setMode('raw')}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded transition-colors ${
                mode === 'raw'
                  ? 'bg-background text-foreground shadow-sm font-medium'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Code2 className="h-3 w-3" />
              Raw
            </button>
          </div>
        )}

        {kind === 'views' && (
          <button
            onClick={() => navigate(`/views/${slug}`)}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium
              text-foreground hover:bg-muted transition-colors duration-fast"
            title="Open the rendered view"
          >
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={2} />
            Open
          </button>
        )}

        {kind === 'research' && (
          <button
            onClick={() => navigate(`/research/${slug}`)}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium
              text-foreground hover:bg-muted transition-colors duration-fast"
            title="Open the rendered research note"
          >
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={2} />
            Open
          </button>
        )}

        {isConfig && (
          <button
            type="button"
            onClick={handleResetConfig}
            disabled={editor.saving}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium
              text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast"
            title="Reset config file to defaults"
          >
            <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
            Reset
          </button>
        )}

        {isLibrary && (
          <button
            type="button"
            onClick={() =>
              subpath ? handleDeleteSubfile() : setDeleteOpen(true)
            }
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium
              text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors duration-fast"
            title={
              subpath
                ? `Delete ${subpath}`
                : `Delete ${kind}/${slug} and clean up harness`
            }
          >
            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
            Delete
          </button>
        )}

        <button
          onClick={save}
          disabled={!dirty || editor.saving}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium
            bg-primary text-primary-foreground hover:bg-primary/90
            disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-fast"
        >
          {editor.saving ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={2} />
          ) : (
            <Save className="h-3.5 w-3.5" strokeWidth={2} />
          )}
          Save
        </button>
      </div>

      {/* Editor surface */}
      <div className="flex-1 min-h-0">
        {editor.loading ? (
          <div className="flex h-full items-center justify-center text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
          </div>
        ) : visualSupported && mode === 'visual' ? (
          <VisualConfigEditor
            kind={kind}
            slug={slug}
            draft={editor.draft}
            setDraft={setDraft}
          />
        ) : (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-muted-foreground">
                <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
              </div>
            }
          >
            <MonacoEditor
              height="100%"
              language={language}
              theme={theme}
              value={editor.draft}
              onChange={(value) => setDraft(value ?? '')}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                wordWrap: 'on',
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 2,
              }}
            />
          </Suspense>
        )}
      </div>

      <DeleteImpactDialog
        open={deleteOpen}
        kind={kind}
        slug={slug}
        onConfirm={handleDeleteConfirm}
        onClose={() => setDeleteOpen(false)}
      />
    </div>
  );
}

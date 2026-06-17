import { Suspense, lazy, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Save, Loader2, AlertCircle, FileText, ExternalLink } from 'lucide-react';
import useFileEditor from '../../hooks/useFileEditor';

// Monaco is heavy — only pulled in once a file is actually opened.
const MonacoEditor = lazy(() => import('@monaco-editor/react'));

const LANGUAGE_BY_KIND = {
  agents: 'markdown',
  skills: 'markdown',
  'custom-instructions': 'markdown',
  'mcp-servers': 'json',
  research: 'markdown',
  views: 'json',
};

function resolveTheme() {
  if (typeof document !== 'undefined' &&
    document.documentElement.classList.contains('dark')) {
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
  const { kind, slug, editor, dirty, setDraft, save } = useFileEditor();
  const navigate = useNavigate();
  const language = LANGUAGE_BY_KIND[kind] || 'plaintext';
  const theme = useMemo(() => resolveTheme(), []);

  return (
    <div className="flex h-full flex-col bg-background">
      {/* Header: filename · dirty dot · save */}
      <div className="flex items-center gap-2 h-12 px-4 border-b border-border shrink-0">
        <FileText className="h-4 w-4 text-muted-foreground shrink-0" strokeWidth={1.75} />
        <span className="text-sm font-medium text-foreground truncate">
          {slug}
        </span>
        <span className="text-xs text-muted-foreground/60">{kind}</span>
        {dirty && (
          <span
            className="h-2 w-2 rounded-full bg-amber-500 shrink-0"
            title="Unsaved changes"
          />
        )}
        <div className="flex-1" />
        {editor.error && (
          <span className="flex items-center gap-1 text-xs text-destructive max-w-[40%] truncate" title={editor.error}>
            <AlertCircle className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            {editor.error}
          </span>
        )}
        {kind === 'views' && (
          <button
            onClick={() => navigate(`/views/${slug}`)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
              text-foreground hover:bg-muted transition-colors duration-fast"
            title="Open the rendered view"
          >
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={2} />
            Open
          </button>
        )}
        <button
          onClick={save}
          disabled={!dirty || editor.saving}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
            bg-primary text-primary-foreground hover:bg-primary/90
            disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-fast"
        >
          {editor.saving
            ? <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={2} />
            : <Save className="h-3.5 w-3.5" strokeWidth={2} />}
          Save
        </button>
      </div>

      {/* Editor surface */}
      <div className="flex-1 min-h-0">
        {editor.loading ? (
          <div className="flex h-full items-center justify-center text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
          </div>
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
    </div>
  );
}

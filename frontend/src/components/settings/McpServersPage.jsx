import { useCallback, useEffect, useState } from 'react';
import {
  Plug,
  Plus,
  Trash2,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  Power,
} from 'lucide-react';
import { API_BASE } from '@/config';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

function slugify(text) {
  return String(text || '')
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

const EMPTY_FORM = {
  slug: '',
  name: '',
  description: '',
  transport: 'http',
  url: '',
  headersText: '',
  command: '',
  argsText: '',
  envText: '',
};

export default function McpServersPage() {
  const [servers, setServers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);
  const [testResults, setTestResults] = useState({});
  const [testingSlug, setTestingSlug] = useState(null);

  const loadServers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/files/mcp-servers`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setServers(await res.json());
    } catch (err) {
      setError(err.message || 'Failed to load MCP servers');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadServers();
  }, [loadServers]);

  const handleToggleEnabled = async (srv) => {
    const payload = { ...srv, enabled: !srv.enabled };
    delete payload.slug;
    try {
      const res = await fetch(`${API_BASE}/api/files/mcp-servers/${srv.slug}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ payload }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await loadServers();
    } catch (err) {
      setError(err.message || 'Failed to update server');
    }
  };

  const handleDelete = async (slug) => {
    try {
      const res = await fetch(`${API_BASE}/api/files/mcp-servers/${slug}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setTestResults((prev) => {
        const next = { ...prev };
        delete next[slug];
        return next;
      });
      await loadServers();
    } catch (err) {
      setError(err.message || 'Failed to delete server');
    }
  };

  const handleTest = async (srv) => {
    setTestingSlug(srv.slug);
    try {
      const res = await fetch(
        `${API_BASE}/api/settings/mcp-servers/${srv.slug}/test`,
        {
          method: 'POST',
          credentials: 'include',
        },
      );
      const data = await res.json();
      setTestResults((prev) => ({ ...prev, [srv.slug]: data }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [srv.slug]: { ok: false, error: err.message || 'Test failed' },
      }));
    } finally {
      setTestingSlug(null);
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setFormError(null);

    const slug = slugify(form.slug || form.name);
    if (!slug) {
      setFormError('Enter a server name or slug.');
      return;
    }

    const payload = {
      name: (form.name || slug).trim(),
      description: form.description.trim(),
      transport: form.transport,
      enabled: true,
      is_builtin: false,
    };

    if (form.transport === 'http') {
      if (!form.url.trim()) {
        setFormError('HTTP transport requires a valid http(s) URL.');
        return;
      }
      payload.url = form.url.trim();
      if (form.headersText.trim()) {
        try {
          payload.headers = JSON.parse(form.headersText);
        } catch {
          setFormError('Headers must be valid JSON (e.g. {"Authorization": "Bearer ..."}).');
          return;
        }
      }
    } else {
      if (!form.command.trim()) {
        setFormError('Stdio transport requires a command (e.g. npx or uvx).');
        return;
      }
      payload.command = form.command.trim();
      payload.args = form.argsText
        .split(/\s+/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (form.envText.trim()) {
        try {
          payload.env = JSON.parse(form.envText);
        } catch {
          setFormError('Env must be valid JSON (e.g. {"API_KEY": "..."}).');
          return;
        }
      }
    }

    setSaving(true);
    try {
      const res = await fetch(`${API_BASE}/api/files/mcp-servers/${slug}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ payload }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `HTTP ${res.status}`);
      }
      setForm(EMPTY_FORM);
      await loadServers();
    } catch (err) {
      setFormError(err.message || 'Failed to save MCP server');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="surface-card rounded-xl p-5">
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            <h2 className="text-sm font-semibold text-foreground flex items-center gap-2">
              <Plug className="h-4 w-4 text-primary" />
              MCP Servers
            </h2>
            <p className="text-xs text-muted-foreground mt-1">
              Connect external Model Context Protocol servers over Streamable HTTP or local stdio.
              Every MCP tool runs through the Ask permission pipeline by default (override per tool
              in Permissions).
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={loadServers}
            disabled={loading}
            className="h-8 bg-card border-border/85"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-primary' : ''}`} />
            Refresh
          </Button>
        </div>

        {error && (
          <div className="mb-3 rounded-lg bg-destructive/10 border border-destructive/25 px-3 py-2 text-xs text-destructive">
            {error}
          </div>
        )}

        {!loading && servers.length === 0 && (
          <div className="rounded-lg border border-dashed border-border/80 bg-surface/40 px-4 py-6 text-center text-xs text-muted-foreground">
            No MCP servers configured yet. Add an HTTP or stdio server below to expose external
            market data, broker, or custom tools to the agent.
          </div>
        )}

        <div className="space-y-3">
          {servers.map((srv) => {
            const testRes = testResults[srv.slug];
            const endpointSummary =
              srv.transport === 'http'
                ? srv.url
                : srv.transport === 'stdio'
                  ? `${srv.command} ${(srv.args || []).join(' ')}`.trim()
                  : srv.module;

            return (
              <div
                key={srv.slug}
                className="rounded-xl border border-border/80 bg-surface/50 p-4 space-y-2.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[13px] font-semibold text-foreground">{srv.name}</span>
                      <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-secondary text-muted-foreground border border-border/60">
                        {srv.transport}
                      </span>
                      <span
                        className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded ring-1 ring-inset ${
                          srv.enabled
                            ? 'bg-success/15 text-success ring-success/25'
                            : 'bg-muted text-muted-foreground ring-border'
                        }`}
                      >
                        {srv.enabled ? 'enabled' : 'disabled'}
                      </span>
                    </div>
                    {srv.description && (
                      <p className="text-xs text-muted-foreground mt-1">{srv.description}</p>
                    )}
                    {endpointSummary && (
                      <p className="text-[11px] font-mono text-muted-foreground/85 mt-1 truncate">
                        {endpointSummary}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label={`Test ${srv.name}`}
                      onClick={() => handleTest(srv)}
                      disabled={testingSlug === srv.slug}
                      className="h-7 text-xs bg-card border-border/80"
                    >
                      <RefreshCw
                        className={`h-3 w-3 ${testingSlug === srv.slug ? 'animate-spin text-primary' : ''}`}
                      />
                      Test
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label={`Toggle ${srv.name}`}
                      onClick={() => handleToggleEnabled(srv)}
                      className="h-7 text-xs bg-card border-border/80"
                    >
                      <Power className="h-3 w-3" />
                      {srv.enabled ? 'Disable' : 'Enable'}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete ${srv.name}`}
                      onClick={() => handleDelete(srv.slug)}
                      className="h-7 px-2 text-muted-foreground hover:text-destructive"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>

                {testRes && (
                  <div
                    className={`rounded-lg px-3 py-2 text-xs border ${
                      testRes.ok
                        ? 'bg-success/10 border-success/25 text-success'
                        : 'bg-destructive/10 border-destructive/25 text-destructive'
                    }`}
                  >
                    {testRes.ok ? (
                      <div className="space-y-1.5">
                        <div className="flex items-center gap-1.5 font-medium">
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                          <span>{testRes.tool_count} tools discovered</span>
                        </div>
                        {testRes.tools?.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {testRes.tools.slice(0, 12).map((t) => (
                              <span
                                key={t.name}
                                className="text-[10.5px] font-mono px-1.5 py-0.5 rounded bg-card/80 text-foreground border border-border/70"
                              >
                                {t.name}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                        <span>{testRes.error}</span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Add new server */}
      <form onSubmit={handleCreate} className="surface-card rounded-xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-[0.08em] text-foreground flex items-center gap-1.5">
            <Plus className="h-3.5 w-3.5 text-primary" />
            Add MCP Server
          </h3>
          <div className="inline-flex rounded-lg bg-secondary p-0.5 border border-border/70">
            {['http', 'stdio'].map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setForm((f) => ({ ...f, transport: t }))}
                className={`px-2.5 py-1 rounded-md text-[11px] font-mono uppercase transition-colors ${
                  form.transport === t
                    ? 'bg-primary text-primary-foreground font-semibold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-muted-foreground">Name</label>
            <Input
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              placeholder="e.g. Polygon Options MCP"
              className="h-8 text-xs"
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-muted-foreground">
              Slug (optional)
            </label>
            <Input
              value={form.slug}
              onChange={(e) => setForm((f) => ({ ...f, slug: e.target.value }))}
              placeholder={slugify(form.name) || 'polygon-options'}
              className="h-8 text-xs font-mono"
            />
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-[11px] font-medium text-muted-foreground">Description</label>
          <Input
            value={form.description}
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
            placeholder="What capabilities this server adds"
            className="h-8 text-xs"
          />
        </div>

        {form.transport === 'http' ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">Endpoint URL</label>
              <Input
                value={form.url}
                onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
                placeholder="https://mcp.example.com/mcp"
                className="h-8 text-xs font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Headers JSON (optional)
              </label>
              <Input
                value={form.headersText}
                onChange={(e) => setForm((f) => ({ ...f, headersText: e.target.value }))}
                placeholder='{"Authorization": "Bearer ..."}'
                className="h-8 text-xs font-mono"
              />
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">Command</label>
              <Input
                value={form.command}
                onChange={(e) => setForm((f) => ({ ...f, command: e.target.value }))}
                placeholder="npx or uvx"
                className="h-8 text-xs font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Args (space-separated)
              </label>
              <Input
                value={form.argsText}
                onChange={(e) => setForm((f) => ({ ...f, argsText: e.target.value }))}
                placeholder="-y @org/mcp-server"
                className="h-8 text-xs font-mono"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Env JSON (optional)
              </label>
              <Input
                value={form.envText}
                onChange={(e) => setForm((f) => ({ ...f, envText: e.target.value }))}
                placeholder='{"API_KEY": "..."}'
                className="h-8 text-xs font-mono"
              />
            </div>
          </div>
        )}

        {formError && (
          <p className="text-xs text-destructive">{formError}</p>
        )}

        <div className="flex justify-end">
          <Button type="submit" size="sm" disabled={saving} className="h-8">
            <Plus className="h-3.5 w-3.5" />
            {saving ? 'Saving…' : 'Save Server'}
          </Button>
        </div>
      </form>
    </div>
  );
}

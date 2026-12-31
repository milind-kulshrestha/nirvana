import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Plug,
  Plus,
  Trash2,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  Power,
  KeyRound,
  Unlink,
  ExternalLink,
  X,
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
  oauthScopes: '',
  command: '',
  argsText: '',
  envText: '',
};

const OAUTH_POLL_INTERVAL_MS = 2000;
const OAUTH_POLL_TIMEOUT_MS = 180000;

export default function McpServersPage() {
  const [servers, setServers] = useState([]);
  const [oauthStatuses, setOauthStatuses] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);
  const [testResults, setTestResults] = useState({});
  const [testingSlug, setTestingSlug] = useState(null);
  const [connectingSlug, setConnectingSlug] = useState(null);
  const [pendingAuth, setPendingAuth] = useState(null); // { slug, url, startedAt }
  const [oauthError, setOauthError] = useState({});
  const pollTimerRef = useRef(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const loadOAuthStatuses = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/mcp-servers/oauth-status`, {
        credentials: 'include',
      });
      if (!res.ok) return {};
      const data = await res.json();
      if (data && typeof data === 'object' && !Array.isArray(data)) {
        setOauthStatuses(data);
        return data;
      }
    } catch {
      // Non-fatal: OAuth status badge simply remains unpopulated.
    }
    return {};
  }, []);

  const loadServers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/files/mcp-servers`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const list = await res.json();
      setServers(list);
      if (Array.isArray(list) && list.some((s) => s.transport === 'http')) {
        await loadOAuthStatuses();
      }
    } catch (err) {
      setError(err.message || 'Failed to load MCP servers');
    } finally {
      setLoading(false);
    }
  }, [loadOAuthStatuses]);

  useEffect(() => {
    loadServers();
    return () => stopPolling();
  }, [loadServers, stopPolling]);

  const handleTest = useCallback(async (srv) => {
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
  }, []);

  // Listen for instant postMessage completion from the OAuth callback tab.
  useEffect(() => {
    const onMessage = async (event) => {
      const msg = event?.data;
      if (!msg || msg.type !== 'nirvana-mcp-oauth-complete') return;
      stopPolling();
      setPendingAuth(null);
      if (msg.ok && msg.slug) {
        setOauthError((prev) => {
          const next = { ...prev };
          delete next[msg.slug];
          return next;
        });
        await loadOAuthStatuses();
        const target = servers.find((s) => s.slug === msg.slug);
        if (target) {
          handleTest(target);
        }
      } else if (msg.slug && msg.error) {
        setOauthError((prev) => ({ ...prev, [msg.slug]: msg.error }));
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [handleTest, loadOAuthStatuses, servers, stopPolling]);

  const handleStartOAuth = async (srv) => {
    stopPolling();
    setConnectingSlug(srv.slug);
    setOauthError((prev) => {
      const next = { ...prev };
      delete next[srv.slug];
      return next;
    });
    try {
      const res = await fetch(
        `${API_BASE}/api/settings/mcp-servers/${srv.slug}/oauth/start`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({}),
        },
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      const authUrl = data.authorization_url;
      if (!authUrl) {
        throw new Error('OAuth start did not return an authorization URL');
      }

      window.open(authUrl, '_blank');
      const startedAt = Date.now();
      setPendingAuth({ slug: srv.slug, url: authUrl, startedAt });

      pollTimerRef.current = setInterval(async () => {
        if (Date.now() - startedAt > OAUTH_POLL_TIMEOUT_MS) {
          stopPolling();
          setPendingAuth(null);
          return;
        }
        const statuses = await loadOAuthStatuses();
        if (statuses?.[srv.slug]?.connected) {
          stopPolling();
          setPendingAuth(null);
          handleTest(srv);
        }
      }, OAUTH_POLL_INTERVAL_MS);
    } catch (err) {
      setOauthError((prev) => ({
        ...prev,
        [srv.slug]: err.message || 'Failed to start OAuth sign-in',
      }));
    } finally {
      setConnectingSlug(null);
    }
  };

  const handleDisconnectOAuth = async (srv) => {
    try {
      const res = await fetch(
        `${API_BASE}/api/settings/mcp-servers/${srv.slug}/oauth`,
        {
          method: 'DELETE',
          credentials: 'include',
        },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await loadOAuthStatuses();
      setTestResults((prev) => {
        const next = { ...prev };
        delete next[srv.slug];
        return next;
      });
    } catch (err) {
      setOauthError((prev) => ({
        ...prev,
        [srv.slug]: err.message || 'Failed to disconnect OAuth',
      }));
    }
  };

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
      if (form.oauthScopes.trim()) {
        payload.oauth = {
          scopes: form.oauthScopes.trim(),
        };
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
              Connect external Model Context Protocol servers over Streamable HTTP (with OAuth 2.1
              PKCE + Dynamic Client Registration) or local stdio. Every MCP tool runs through the
              Ask permission pipeline by default (override per tool in Permissions).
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
            const oauth = oauthStatuses[srv.slug];
            const isPending = pendingAuth?.slug === srv.slug;
            const errMsg = oauthError[srv.slug];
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
                      {srv.transport === 'http' && oauth?.connected && (
                        <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded ring-1 ring-inset bg-primary/15 text-primary ring-primary/30">
                          oauth connected
                        </span>
                      )}
                      {srv.transport === 'http' && !oauth?.connected && oauth?.expired && (
                        <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded ring-1 ring-inset bg-amber-500/15 text-amber-500 ring-amber-500/30">
                          oauth expired
                        </span>
                      )}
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

                  <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                    {srv.transport === 'http' && (
                      oauth?.connected ? (
                        <Button
                          variant="outline"
                          size="sm"
                          aria-label={`Disconnect OAuth ${srv.name}`}
                          onClick={() => handleDisconnectOAuth(srv)}
                          className="h-7 text-xs bg-card border-border/80"
                        >
                          <Unlink className="h-3 w-3" />
                          Disconnect
                        </Button>
                      ) : (
                        <Button
                          variant="outline"
                          size="sm"
                          aria-label={`Connect OAuth ${srv.name}`}
                          onClick={() => handleStartOAuth(srv)}
                          disabled={connectingSlug === srv.slug}
                          className="h-7 text-xs bg-card border-border/80"
                        >
                          <KeyRound className="h-3 w-3" />
                          {connectingSlug === srv.slug ? 'Starting…' : 'Connect'}
                        </Button>
                      )
                    )}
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

                {isPending && (
                  <div className="rounded-lg px-3 py-2 text-xs border bg-primary/10 border-primary/25 text-foreground flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2">
                      <RefreshCw className="h-3.5 w-3.5 animate-spin text-primary shrink-0" />
                      <span>
                        Complete sign-in in your browser to finish connecting.
                      </span>
                      <a
                        href={pendingAuth.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                      >
                        Open login page
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        stopPolling();
                        setPendingAuth(null);
                      }}
                      className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1"
                    >
                      <X className="h-3 w-3" />
                      Cancel
                    </button>
                  </div>
                )}

                {errMsg && (
                  <div className="rounded-lg px-3 py-2 text-xs border bg-destructive/10 border-destructive/25 text-destructive flex items-center gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    <span>{errMsg}</span>
                  </div>
                )}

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
                            {testRes.tools.length > 12 && (
                              <span className="text-[10.5px] font-mono px-1.5 py-0.5 text-muted-foreground">
                                +{testRes.tools.length - 12} more
                              </span>
                            )}
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <div className="flex items-center gap-1.5">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          <span>{testRes.error}</span>
                        </div>
                        {testRes.auth_required && srv.transport === 'http' && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleStartOAuth(srv)}
                            disabled={connectingSlug === srv.slug}
                            className="h-6 text-[11px] bg-card border-border/80 text-foreground"
                          >
                            <KeyRound className="h-3 w-3" />
                            Sign in with OAuth
                          </Button>
                        )}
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
              placeholder="e.g. Interactive Brokers MCP"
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
              placeholder={slugify(form.name) || 'ibkr'}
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
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">Endpoint URL</label>
              <Input
                value={form.url}
                onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
                placeholder="https://api.ibkr.com/v1/api/mcp-public"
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
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                OAuth Scopes (optional)
              </label>
              <Input
                value={form.oauthScopes}
                onChange={(e) => setForm((f) => ({ ...f, oauthScopes: e.target.value }))}
                placeholder="Auto-discovered if blank"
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

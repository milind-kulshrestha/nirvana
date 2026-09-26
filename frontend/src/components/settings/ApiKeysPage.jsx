import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Separator } from '@/components/ui/separator';
import { Badge } from '@/components/ui/badge';
import { Eye, EyeOff, CheckCircle, XCircle, Loader2, ChevronDown, ChevronRight } from 'lucide-react';
import { API_BASE } from '../../config';

/**
 * Provider/service keys: OpenRouter (primary, #304), then Tavily, Exa, and
 * FRED (macro calendar data, not a chat provider). Direct provider keys
 * (Anthropic, OpenAI, Google, Groq, ZhipuAI) are flagged `advanced` and render
 * in a collapsed "Advanced" section.
 *
 * Only Anthropic gets a "Test" button (it's the only one we can validate
 * end-to-end via /api/chat/health). The others save silently; the chat
 * routing falls back to whichever model has a key configured.
 */
const PROVIDERS = [
  {
    field: 'openrouter_api_key',
    label: 'OpenRouter',
    placeholder: 'sk-or-v1-...',
    link: 'https://openrouter.ai/keys',
    linkLabel: 'openrouter.ai/keys',
  },
  {
    field: 'anthropic_api_key',
    label: 'Anthropic',
    placeholder: 'sk-ant-...',
    link: 'https://console.anthropic.com',
    linkLabel: 'console.anthropic.com',
    hasTest: true,
    advanced: true,
  },
  {
    field: 'openai_api_key',
    label: 'OpenAI',
    placeholder: 'sk-...',
    link: 'https://platform.openai.com/api-keys',
    linkLabel: 'platform.openai.com',
    advanced: true,
  },
  {
    field: 'google_api_key',
    label: 'Google',
    placeholder: 'AIza...',
    link: 'https://aistudio.google.com/apikey',
    linkLabel: 'aistudio.google.com',
    advanced: true,
  },
  {
    field: 'groq_api_key',
    label: 'Groq',
    placeholder: 'gsk_...',
    link: 'https://console.groq.com/keys',
    linkLabel: 'console.groq.com',
    advanced: true,
  },
  {
    field: 'tavily_api_key',
    label: 'Tavily (web search)',
    placeholder: 'tvly-...',
    link: 'https://app.tavily.com',
    linkLabel: 'app.tavily.com',
  },
  {
    field: 'exa_api_key',
    label: 'Exa (web search)',
    placeholder: 'exa-...',
    link: 'https://dashboard.exa.ai/api-keys',
    linkLabel: 'dashboard.exa.ai',
  },
  {
    field: 'fred_api_key',
    label: 'FRED (macro calendar)',
    placeholder: '32-char key',
    link: 'https://fred.stlouisfed.org/docs/api/api_key.html',
    linkLabel: 'fred.stlouisfed.org',
  },
  {
    field: 'zai_api_key',
    label: 'Z.AI (GLM)',
    placeholder: 'your-zai-key',
    link: 'https://open.bigmodel.cn/usercenter/apikeys',
    linkLabel: 'open.bigmodel.cn',
    advanced: true,
  },
];

// Kalshi needs two credentials: an API key-ID and an RSA/EC private key (PEM).
// Both are masked secrets; the PEM is paste-only (multiline text, no file path).
const KALSHI_FIELDS = ['kalshi_api_key_id', 'kalshi_private_key_pem'];

const PRIMARY = PROVIDERS.filter((p) => !p.advanced);
const ADVANCED = PROVIDERS.filter((p) => p.advanced);

export default function ApiKeysPage() {
  const [masked, setMasked] = useState({});
  const [drafts, setDrafts] = useState({});
  const [reveal, setReveal] = useState({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [testStatus, setTestStatus] = useState(null); // 'testing'|'success'|'error'|null
  const [showAdvanced, setShowAdvanced] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE}/api/settings`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : {}))
      .then((data) => {
        const m = {};
        for (const p of PROVIDERS) m[p.field] = data[p.field] || '';
        for (const f of KALSHI_FIELDS) m[f] = data[f] || '';
        setMasked(m);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const setDraft = (field, value) =>
    setDrafts((d) => ({ ...d, [field]: value }));

  const save = async () => {
    setSaving(true);
    setSaved(false);
    const body = {};
    for (const [k, v] of Object.entries(drafts)) {
      if (v && !v.includes('*')) body[k] = v;
    }
    try {
      const res = await fetch(`${API_BASE}/api/settings`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        const data = await res.json();
        const m = {};
        for (const p of PROVIDERS) m[p.field] = data[p.field] || '';
        for (const f of KALSHI_FIELDS) m[f] = data[f] || '';
        setMasked(m);
        setDrafts({});
        setSaved(true);
        setTimeout(() => setSaved(false), 3000);
      }
    } finally {
      setSaving(false);
    }
  };

  const testAnthropic = async () => {
    setTestStatus('testing');
    try {
      const draft = drafts.anthropic_api_key;
      if (draft) {
        await fetch(`${API_BASE}/api/settings`, {
          method: 'PUT',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ anthropic_api_key: draft }),
        });
      }
      const r = await fetch(`${API_BASE}/api/chat/health`, { credentials: 'include' });
      setTestStatus(r.ok ? 'success' : 'error');
    } catch {
      setTestStatus('error');
    }
    setTimeout(() => setTestStatus(null), 5000);
  };

  const renderField = (p) => (
    <div className="space-y-2">
      <Label htmlFor={p.field}>{p.label}</Label>
      {masked[p.field] && (
        <p className="text-xs text-muted-foreground">
          Current: <code className="bg-muted px-1 py-0.5 rounded text-xs">{masked[p.field]}</code>
        </p>
      )}
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Input
            id={p.field}
            type={reveal[p.field] ? 'text' : 'password'}
            placeholder={p.placeholder}
            value={drafts[p.field] || ''}
            onChange={(e) => setDraft(p.field, e.target.value)}
          />
          <button
            type="button"
            onClick={() => setReveal((r) => ({ ...r, [p.field]: !r[p.field] }))}
            className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            aria-label={reveal[p.field] ? 'Hide key' : 'Show key'}
          >
            {reveal[p.field] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        </div>
        {p.hasTest && (
          testStatus === 'testing' ? (
            <Button variant="outline" size="sm" disabled>
              <Loader2 className="mr-1 h-3 w-3 animate-spin" />
              Testing
            </Button>
          ) : testStatus === 'success' ? (
            <Badge variant="success" className="gap-1">
              <CheckCircle className="h-3 w-3" />
              Valid
            </Badge>
          ) : testStatus === 'error' ? (
            <Badge variant="destructive" className="gap-1">
              <XCircle className="h-3 w-3" />
              Invalid
            </Badge>
          ) : (
            <Button variant="outline" size="sm" onClick={testAnthropic}>
              Test
            </Button>
          )
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        Get a key at{' '}
        <a href={p.link} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">
          {p.linkLabel}
        </a>
      </p>
    </div>
  );

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  const dirty = Object.values(drafts).some((v) => v && !v.includes('*'));

  return (
    <Card>
      <CardHeader>
        <CardTitle>API Keys</CardTitle>
        <CardDescription>
          OpenRouter is the one key the agent needs. Direct provider keys live
          under Advanced — add one and the model picker will surface its models.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {PRIMARY.map((p, idx) => (
          <div key={p.field}>
            {idx > 0 && <Separator className="mb-6" />}
            {renderField(p)}
            {idx === 0 && (
              <div className="mt-6">
                <button
                  type="button"
                  onClick={() => setShowAdvanced((v) => !v)}
                  aria-expanded={showAdvanced}
                  className="flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  {showAdvanced ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  Advanced
                </button>
                <p className="text-xs text-muted-foreground mt-1">
                  Direct provider keys. Optional when an OpenRouter key is set.
                </p>
                {showAdvanced && (
                  <div className="mt-4 space-y-6 border-l border-border pl-4">
                    {ADVANCED.map((a) => (
                      <div key={a.field}>{renderField(a)}</div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}

        <Separator className="mb-6" />

        {/* Kalshi prediction-market credentials (#143): key-ID + PEM private key. */}
        <div className="space-y-4">
          <div>
            <Label className="text-base">Kalshi (prediction markets)</Label>
            <p className="text-xs text-muted-foreground mt-1">
              Enables live Kalshi data and cross-platform arbitrage. Create an
              API key at{' '}
              <a
                href="https://kalshi.com/account/api"
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline"
              >
                kalshi.com/account/api
              </a>
              .
            </p>
          </div>

          <div className="space-y-2">
            <Label htmlFor="kalshi_api_key_id">API Key ID</Label>
            {masked.kalshi_api_key_id && (
              <p className="text-xs text-muted-foreground">
                Current: <code className="bg-muted px-1 py-0.5 rounded text-xs">{masked.kalshi_api_key_id}</code>
              </p>
            )}
            <div className="relative">
              <Input
                id="kalshi_api_key_id"
                type={reveal.kalshi_api_key_id ? 'text' : 'password'}
                placeholder="e.g. 1a2b3c4d-…"
                value={drafts.kalshi_api_key_id || ''}
                onChange={(e) => setDraft('kalshi_api_key_id', e.target.value)}
              />
              <button
                type="button"
                onClick={() => setReveal((r) => ({ ...r, kalshi_api_key_id: !r.kalshi_api_key_id }))}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                aria-label={reveal.kalshi_api_key_id ? 'Hide key' : 'Show key'}
              >
                {reveal.kalshi_api_key_id ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="kalshi_private_key_pem">Private Key (PEM)</Label>
            {masked.kalshi_private_key_pem && (
              <p className="text-xs text-muted-foreground">
                Current: <code className="bg-muted px-1 py-0.5 rounded text-xs">configured</code>
              </p>
            )}
            <textarea
              id="kalshi_private_key_pem"
              rows={5}
              placeholder="Paste the full PEM contents, including the BEGIN/END lines"
              value={drafts.kalshi_private_key_pem || ''}
              onChange={(e) => setDraft('kalshi_private_key_pem', e.target.value)}
              className="w-full rounded-md border border-border bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          {saved && (
            <span className="text-sm text-success flex items-center gap-1">
              <CheckCircle className="h-4 w-4" />
              Saved
            </span>
          )}
          <Button onClick={save} disabled={saving || !dirty}>
            {saving ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving…</> : 'Save'}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

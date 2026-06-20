import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Separator } from '@/components/ui/separator';
import { Badge } from '@/components/ui/badge';
import { Eye, EyeOff, CheckCircle, XCircle, Loader2 } from 'lucide-react';
import { API_BASE } from '../../config';

/**
 * Provider/service keys: Anthropic (required), OpenAI, Google, Groq, Tavily,
 * Exa, and FRED (macro calendar data, not a chat provider).
 *
 * Only Anthropic gets a "Test" button (it's the only one we can validate
 * end-to-end via /api/chat/health). The others save silently; the chat
 * routing falls back to whichever model has a key configured.
 */
const PROVIDERS = [
  {
    field: 'anthropic_api_key',
    label: 'Anthropic',
    placeholder: 'sk-ant-...',
    link: 'https://console.anthropic.com',
    linkLabel: 'console.anthropic.com',
    hasTest: true,
  },
  {
    field: 'openai_api_key',
    label: 'OpenAI',
    placeholder: 'sk-...',
    link: 'https://platform.openai.com/api-keys',
    linkLabel: 'platform.openai.com',
  },
  {
    field: 'google_api_key',
    label: 'Google',
    placeholder: 'AIza...',
    link: 'https://aistudio.google.com/apikey',
    linkLabel: 'aistudio.google.com',
  },
  {
    field: 'groq_api_key',
    label: 'Groq',
    placeholder: 'gsk_...',
    link: 'https://console.groq.com/keys',
    linkLabel: 'console.groq.com',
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
];

export default function ApiKeysPage() {
  const [masked, setMasked] = useState({});
  const [drafts, setDrafts] = useState({});
  const [reveal, setReveal] = useState({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [testStatus, setTestStatus] = useState(null); // 'testing'|'success'|'error'|null

  useEffect(() => {
    fetch(`${API_BASE}/api/settings`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : {}))
      .then((data) => {
        const m = {};
        for (const p of PROVIDERS) m[p.field] = data[p.field] || '';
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
          Anthropic is required for the agent. Other providers are optional —
          add a key and the model picker will surface its models.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {PROVIDERS.map((p, idx) => (
          <div key={p.field}>
            {idx > 0 && <Separator className="mb-6" />}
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
          </div>
        ))}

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

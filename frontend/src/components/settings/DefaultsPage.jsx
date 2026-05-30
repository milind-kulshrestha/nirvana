import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { CheckCircle, Loader2 } from 'lucide-react';
import { API_BASE } from '../../config';

/**
 * Fallback model used when a conversation has no model override and the
 * agent file doesn't specify one. The harness silently falls back to
 * DEFAULT_MODEL when the configured ID isn't in MODEL_REGISTRY or lacks an
 * API key — so this picker is the single user-facing default knob.
 */
export default function DefaultsPage() {
  const [models, setModels] = useState([]);
  const [current, setCurrent] = useState('');
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    Promise.all([
      fetch(`${API_BASE}/api/settings`, { credentials: 'include' }).then((r) => r.json()),
      fetch(`${API_BASE}/api/settings/models`, { credentials: 'include' }).then((r) => r.json()),
    ])
      .then(([settings, modelList]) => {
        setModels(Array.isArray(modelList) ? modelList : []);
        const def = settings.default_model || 'anthropic/claude-sonnet-4-6';
        setCurrent(def);
        setDraft(def);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const save = async () => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ default_model: draft }),
      });
      if (res.ok) {
        setCurrent(draft);
        setSaved(true);
        setTimeout(() => setSaved(false), 3000);
      }
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  // Group models by provider for the optgroup hierarchy.
  const byProvider = models.reduce((acc, m) => {
    (acc[m.provider] ||= []).push(m);
    return acc;
  }, {});

  return (
    <Card>
      <CardHeader>
        <CardTitle>Model Defaults</CardTitle>
        <CardDescription>
          The model the agent uses when neither the conversation nor the
          agent file overrides it. If the configured model is unavailable,
          the harness silently falls back to Anthropic Sonnet 4.6.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="default-model">Default model</Label>
          <select
            id="default-model"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            className="w-full px-3 py-2 rounded-md border border-border bg-background text-sm
              focus:outline-none focus:ring-2 focus:ring-ring"
          >
            {Object.entries(byProvider).map(([provider, list]) => (
              <optgroup key={provider} label={provider}>
                {list.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          {saved && (
            <span className="text-sm text-success flex items-center gap-1">
              <CheckCircle className="h-4 w-4" />
              Saved
            </span>
          )}
          <Button onClick={save} disabled={saving || draft === current}>
            {saving ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Saving…</> : 'Save'}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { CheckCircle, Loader2 } from 'lucide-react';
import { API_BASE } from '../../config';

/**
 * Permissions are a pair of fnmatch pattern lists (allow / deny). The
 * harness's permission pipeline checks deny first, then allow, then falls
 * back to per-tool classification (READ → Allow, WRITE/DESTRUCTIVE → Ask).
 *
 * UI is intentionally raw: one pattern per line in two textareas. The
 * agent's tool catalog has ~15 tools at the moment; a full per-tool grid
 * would be bigger than it earns until that catalog grows.
 */
export default function PermissionsPage() {
  const [allow, setAllow] = useState('');
  const [deny, setDeny] = useState('');
  const [original, setOriginal] = useState({ allow: '', deny: '' });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE}/api/settings/permissions`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : { allow: [], deny: [] }))
      .then((data) => {
        const a = (data.allow || []).join('\n');
        const d = (data.deny || []).join('\n');
        setAllow(a);
        setDeny(d);
        setOriginal({ allow: a, deny: d });
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const parse = (text) =>
    text.split('\n').map((s) => s.trim()).filter(Boolean);

  const save = async () => {
    setSaving(true);
    setSaved(false);
    try {
      const res = await fetch(`${API_BASE}/api/settings/permissions`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ allow: parse(allow), deny: parse(deny) }),
      });
      if (res.ok) {
        setOriginal({ allow, deny });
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

  const dirty = allow !== original.allow || deny !== original.deny;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Permissions</CardTitle>
        <CardDescription>
          Pattern lists (fnmatch globs, one per line) that override the
          agent's default per-tool classification.
          <br />
          Resolution: deny wins, then allow, then the tool's own
          read/write/destructive classification.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-1.5">
          <Label htmlFor="allow">Allow patterns</Label>
          <textarea
            id="allow"
            value={allow}
            onChange={(e) => setAllow(e.target.value)}
            placeholder={'get_*\nsearch_*'}
            rows={5}
            className="w-full px-3 py-2 rounded-md border border-border bg-background text-sm font-mono
              focus:outline-none focus:ring-2 focus:ring-ring"
          />
          <p className="text-xs text-muted-foreground">
            Matched tools run without a confirmation prompt.
          </p>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="deny">Deny patterns</Label>
          <textarea
            id="deny"
            value={deny}
            onChange={(e) => setDeny(e.target.value)}
            placeholder={'delete_*\nshell_exec'}
            rows={5}
            className="w-full px-3 py-2 rounded-md border border-border bg-background text-sm font-mono
              focus:outline-none focus:ring-2 focus:ring-ring"
          />
          <p className="text-xs text-muted-foreground">
            Matched tools are blocked outright; the agent sees a "denied"
            tool result and routes around them.
          </p>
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

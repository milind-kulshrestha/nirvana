import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Separator } from '@/components/ui/separator';
import { Trash2, Loader2, CheckCircle, AlertCircle } from 'lucide-react';
import { API_BASE } from '../../config';
import ConfirmDialog from '../workspace/ConfirmDialog';

export default function PrivacyPage() {
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [clearedCount, setClearedCount] = useState(null);
  const [clearError, setClearError] = useState(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/auth/me`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : {}))
      .then((data) => {
        if (typeof data.ai_memory_enabled === 'boolean') {
          setEnabled(data.ai_memory_enabled);
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const toggle = async (next) => {
    setSaving(true);
    // Optimistic flip so the switch responds instantly.
    setEnabled(next);
    try {
      const res = await fetch(`${API_BASE}/api/auth/me`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ai_memory_enabled: next }),
      });
      if (!res.ok) setEnabled(!next); // revert on failure
    } catch {
      setEnabled(!next);
    } finally {
      setSaving(false);
    }
  };

  const clearAllFacts = async () => {
    const res = await fetch(`${API_BASE}/api/memory/facts`, {
      method: 'DELETE',
      credentials: 'include',
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    setClearedCount(data.deleted ?? 0);
    setClearError(null);
    setTimeout(() => setClearedCount(null), 6000);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );
  }

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Privacy & Memory</CardTitle>
          <CardDescription>
            Control whether the agent retains durable facts across conversations.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex items-center justify-between">
            <div className="space-y-0.5">
              <Label htmlFor="memory-toggle">AI memory</Label>
              <p className="text-xs text-muted-foreground">
                When on, the agent saves preferences and stable facts to a
                durable memory store. When off, new threads start fresh and
                the agent ignores any existing facts.
              </p>
            </div>
            <Switch
              id="memory-toggle"
              checked={enabled}
              onCheckedChange={toggle}
              disabled={saving}
            />
          </div>

          <Separator />

          <div className="space-y-2">
            <Label>Stored memory facts</Label>
            <p className="text-xs text-muted-foreground">
              Removes every fact the agent has saved about you. Active
              conversations' session memory is unaffected — clear that from
              the per-thread Memory drawer.
            </p>
            <div className="flex items-center gap-3 pt-1">
              <Button
                variant="outline"
                onClick={() => setConfirmOpen(true)}
                className="text-destructive hover:text-destructive"
              >
                <Trash2 className="mr-2 h-4 w-4" strokeWidth={1.75} />
                Clear all memory facts
              </Button>
              {clearedCount !== null && (
                <span className="text-sm text-success flex items-center gap-1">
                  <CheckCircle className="h-4 w-4" />
                  Cleared {clearedCount} fact{clearedCount === 1 ? '' : 's'}.
                </span>
              )}
              {clearError && (
                <span className="text-sm text-destructive flex items-center gap-1">
                  <AlertCircle className="h-4 w-4" />
                  {clearError}
                </span>
              )}
            </div>
          </div>
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirmOpen}
        title="Clear all memory facts?"
        description="This removes every long-term fact the agent has saved about you. Cannot be undone."
        confirmLabel="Clear"
        onConfirm={clearAllFacts}
        onClose={() => setConfirmOpen(false)}
      />
    </>
  );
}

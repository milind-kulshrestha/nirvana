import { useState } from 'react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Separator } from '@/components/ui/separator';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RotateCcw, Loader2, CheckCircle, AlertCircle } from 'lucide-react';
import { API_BASE } from '../../config';
import useFilesStore from '../../stores/filesStore';

const VERSION = '0.1.0';

export default function AboutPage() {
  const [resetState, setResetState] = useState(null); // 'busy'|'success'|'error'|null
  const [resetMessage, setResetMessage] = useState('');
  const loadAllFiles = useFilesStore((s) => s.loadAll);

  const resetStarters = async () => {
    setResetState('busy');
    setResetMessage('');
    try {
      const res = await fetch(`${API_BASE}/api/settings/reset-starters`, {
        method: 'POST',
        credentials: 'include',
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      const total = Object.values(data.restored || {})
        .reduce((acc, slugs) => acc + (slugs?.length || 0), 0);
      setResetState('success');
      setResetMessage(
        total === 0
          ? 'Nothing missing — your library is already complete.'
          : `Restored ${total} starter file${total === 1 ? '' : 's'}.`,
      );
      // Refresh sidebar so the restored files appear immediately.
      loadAllFiles();
    } catch (err) {
      setResetState('error');
      setResetMessage(err.message || 'Reset failed.');
    }
    setTimeout(() => { setResetState(null); setResetMessage(''); }, 6000);
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>About</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Row label="Application" value="Nirvana" />
          <Separator />
          <Row label="Version" value={<Badge variant="secondary">{VERSION}</Badge>} />
          <Separator />
          <Row
            label="Market data"
            value={
              <a
                href="https://finance.yahoo.com" target="_blank" rel="noopener noreferrer"
                className="text-primary hover:underline"
              >
                Yahoo Finance + SEC EDGAR
              </a>
            }
          />
          <Separator />
          <Row
            label="AI assistant"
            value={
              <a
                href="https://anthropic.com" target="_blank" rel="noopener noreferrer"
                className="text-primary hover:underline"
              >
                Anthropic Claude
              </a>
            }
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Reset to starters</CardTitle>
          <CardDescription>
            Restore any starter agent, skill, custom instruction, or MCP
            server file that's been deleted. Your existing edits are
            preserved — only missing slugs are re-seeded.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex items-center gap-3">
            <Button
              variant="outline"
              onClick={resetStarters}
              disabled={resetState === 'busy'}
            >
              {resetState === 'busy'
                ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Restoring…</>
                : <><RotateCcw className="mr-2 h-4 w-4" />Restore missing starters</>}
            </Button>
            {resetState === 'success' && (
              <span className="text-sm text-success flex items-center gap-1">
                <CheckCircle className="h-4 w-4" />
                {resetMessage}
              </span>
            )}
            {resetState === 'error' && (
              <span className="text-sm text-destructive flex items-center gap-1">
                <AlertCircle className="h-4 w-4" />
                {resetMessage}
              </span>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="text-sm">{value}</span>
    </div>
  );
}

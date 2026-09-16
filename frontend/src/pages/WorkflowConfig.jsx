import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Clock, ExternalLink, Loader2, Trash2 } from 'lucide-react';
import { API_BASE } from '../config';
import { humanizeSchedule } from '../lib/schedule';
import { Button } from '../components/ui/button';
import { Textarea } from '../components/ui/textarea';
import { Label } from '../components/ui/label';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../components/ui/dialog';
import CompositionChips from '../components/composer/CompositionChips';
import { ScheduleEditor } from '../components/views/ScheduleEditor';

function fmtRunTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

// The workflow *config* surface: prompt / agent / model / skills / tools /
// schedule for one view. The view page (/views/:slug) is the pure output; a run
// regenerates its blocks. A view file is both — so we PUT the whole view back
// with the edited workflow (full replace), the same contract the runner relies
// on to keep the workflow attached across runs.
export default function WorkflowConfig() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const [view, setView] = useState(undefined); // undefined=loading, null=missing
  const [draft, setDraft] = useState(null);
  const [scheduleOptions, setScheduleOptions] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [saved, setSaved] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    // Option set for the schedule editor, single-sourced from the #176 validator.
    fetch(`${API_BASE}/api/settings/schedule-options`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then(setScheduleOptions)
      .catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
          credentials: 'include',
        });
        if (cancelled) return;
        if (!res.ok) {
          setView(null);
          return;
        }
        const v = await res.json();
        if (cancelled) return;
        setView(v);
        setDraft(v.workflow ?? { prompt: '' });
      } catch {
        if (!cancelled) setView(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [slug]);

  const deleteWorkflow = useCallback(async () => {
    setDeleting(true);
    try {
      await fetch(`${API_BASE}/api/files/views/${slug}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      navigate('/workflows');
    } finally {
      setDeleting(false);
    }
  }, [slug, navigate]);

  const setField = (key, value) => {
    setSaved(false);
    setDraft((w) => ({ ...w, [key]: value }));
  };

  const save = useCallback(async () => {
    setSaving(true);
    setSaveError(null);
    try {
      // Full-replace PUT: send the whole view with the edited workflow so title,
      // blocks, and every persona field round-trip (the validator rejects a
      // partial). Matches the AutomationPanel contract this page replaces.
      const nextView = { ...view, workflow: draft };
      const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payload: nextView }),
      });
      if (!res.ok) {
        // The validator returns 422 {detail: "<field-named message>"} (#176);
        // surface it verbatim so the user sees which field was rejected.
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `HTTP ${res.status}`);
      }
      setView(await res.json());
      setSaved(true);
    } catch (err) {
      setSaveError(err.message);
    } finally {
      setSaving(false);
    }
  }, [slug, view, draft]);

  if (view === undefined) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" strokeWidth={2} />
      </div>
    );
  }
  if (view === null) {
    return (
      <div className="p-6 text-sm text-muted-foreground italic">
        No view named “{slug}”. Create one from the Workflows list, or ask the
        agent in chat.
      </div>
    );
  }

  const wf = draft ?? {};
  const lastRun = view.last_run;
  const lastRunAt = lastRun?.completed_at ? fmtRunTime(lastRun.completed_at) : null;
  const scheduleText = wf.schedule ? humanizeSchedule(wf.schedule) : null;

  return (
    <div className="h-full overflow-y-auto bg-background">
      <div className="max-w-3xl mx-auto px-6 py-6 space-y-5">
        {/* Header */}
        <div className="flex items-start gap-2">
          <button
            onClick={() => navigate('/workflows')}
            className="mt-0.5 shrink-0 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            title="Back to Workflows"
            aria-label="Back to Workflows"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={2} />
          </button>
          <div className="flex-1 min-w-0">
            <h1 className="text-lg font-semibold text-foreground truncate">
              {view.title}
            </h1>
            <p className="text-sm text-muted-foreground">
              Configure what this workflow runs. Running it regenerates the view.
            </p>
          </div>
          <button
            onClick={() => navigate(`/views/${slug}`)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
              text-foreground hover:bg-muted transition-colors shrink-0"
            title="Open the view output"
          >
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={2} />
            View output
          </button>
          <button
            onClick={() => setConfirmDelete(true)}
            className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-destructive transition-colors shrink-0"
            title="Delete workflow"
            aria-label="Delete workflow"
          >
            <Trash2 className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
          <DialogContent className="max-w-sm">
            <DialogHeader>
              <DialogTitle>Delete workflow?</DialogTitle>
              <DialogDescription>
                "{view?.title}" will be permanently deleted. This cannot be undone.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button variant="outline" size="sm" onClick={() => setConfirmDelete(false)} disabled={deleting}>
                Cancel
              </Button>
              <Button
                variant="destructive"
                size="sm"
                onClick={deleteWorkflow}
                disabled={deleting}
              >
                {deleting ? 'Deleting…' : 'Delete'}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Schedule + last run summary */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {scheduleText && (
            <span className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5" strokeWidth={2} />
              {scheduleText}
            </span>
          )}
          <span>
            Last run:{' '}
            {lastRunAt ? (
              <span className="text-foreground">
                {lastRunAt}
                {lastRun?.status ? ` · ${lastRun.status}` : ''}
              </span>
            ) : (
              'never'
            )}
          </span>
        </div>

        {/* Config form */}
        <div className="space-y-4 rounded-lg border border-border bg-card p-4">
          <div className="space-y-1.5">
            <Label>Agent, model &amp; tools</Label>
            <CompositionChips
              agent={wf.agent_slug ?? null}
              onAgentChange={(agentSlug) => setField('agent_slug', agentSlug)}
              model={wf.model ?? ''}
              onModelChange={(id) => setField('model', id)}
              skills={wf.skill_slugs ?? []}
              instructions={wf.custom_instruction_slugs ?? []}
              onToolsChange={(s, i) =>
                setDraft((w) => ({
                  ...w,
                  skill_slugs: s,
                  custom_instruction_slugs: i,
                }))
              }
              disabled={saving}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="wf-prompt">Prompt</Label>
            <Textarea
              id="wf-prompt"
              value={wf.prompt ?? ''}
              onChange={(e) => setField('prompt', e.target.value)}
              rows={6}
              aria-label="Workflow prompt"
            />
          </div>

          {scheduleOptions && (
            <div className="space-y-1.5">
              <Label>Schedule</Label>
              <ScheduleEditor
                value={wf.schedule}
                options={scheduleOptions}
                onChange={(sched) => setField('schedule', sched)}
                disabled={saving}
              />
            </div>
          )}

          {saveError && (
            <p className="text-xs text-destructive">Save failed: {saveError}</p>
          )}
          <div className="flex items-center gap-3">
            <Button size="sm" onClick={save} disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </Button>
            {saved && !saving && (
              <span className="text-xs text-success">Saved</span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ChevronDown, Clock, Loader2, Pencil, RefreshCw } from 'lucide-react';
import { API_BASE } from '../config';
import BlockRenderer from '../components/blocks/BlockRenderer';
import {
  alignResolved,
  collectBlockBindings,
} from '../components/blocks/viewBindings';
import useBindings from '../hooks/useBindings';
import { humanizeSchedule } from '../lib/schedule';
import { Button } from '../components/ui/button';
import { Textarea } from '../components/ui/textarea';
import { Label } from '../components/ui/label';
import CompositionChips from '../components/composer/CompositionChips';
import { ScheduleEditor } from '../components/views/ScheduleEditor';

export default function ViewPage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const [view, setView] = useState(undefined); // undefined=first load, null=404
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState(false);

  const fetchView = useCallback(async () => {
    const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
      credentials: 'include',
    });
    if (res.status === 404) {
      setView(null);
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    setView(await res.json());
  }, [slug]);

  useEffect(() => {
    let cancelled = false;
    // P3 (#114): don't blank the view on slug change — keep the previous one
    // mounted (dimmed) so the tab switch never flashes a spinner/empty frame.
    setLoading(true);
    setError(null);
    (async () => {
      try {
        if (!cancelled) await fetchView();
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [slug, fetchView]);

  // Refresh: kick off the view's workflow run, poll to completion, re-fetch.
  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    setRefreshError(false);
    try {
      const startRes = await fetch(
        `${API_BASE}/api/files/views/${slug}/run`,
        { method: 'POST', credentials: 'include' },
      );
      if (!startRes.ok) throw new Error(`HTTP ${startRes.status}`);
      const { run_id } = await startRes.json();

      // Poll until the run is done. ponytail: fixed 1.5s interval; a
      // headless workflow run is coarse-grained, backoff isn't worth it.
      for (;;) {
        await new Promise((r) => setTimeout(r, 1500));
        const pollRes = await fetch(
          `${API_BASE}/api/files/views/${slug}/run/${run_id}`,
          { credentials: 'include' },
        );
        if (!pollRes.ok) throw new Error(`HTTP ${pollRes.status}`);
        const { status } = await pollRes.json();
        if (status === 'completed') break;
        if (status === 'failed') throw new Error('run failed');
      }
      await fetchView();
    } catch {
      setRefreshError(true);
    } finally {
      setRefreshing(false);
    }
  }, [slug, fetchView]);

  const { bindings, slots } = useMemo(
    () => collectBlockBindings(view?.blocks),
    [view],
  );
  const { results } = useBindings(bindings);
  const resolved = useMemo(
    () => alignResolved(view?.blocks, slots, results),
    [view, slots, results],
  );

  if (error) {
    return (
      <div className="p-6 text-sm text-destructive">
        Failed to load view: {error}
      </div>
    );
  }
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
        No view named “{slug}” — ask the agent to build one, or create it in
        the file browser.
      </div>
    );
  }

  return (
    <div className={`h-full overflow-y-auto bg-background transition-opacity duration-250 ${loading ? 'opacity-60' : 'opacity-100'}`}>
      <div className="max-w-3xl mx-auto px-6 py-6 space-y-4">
        {/* Header */}
        <div className="flex items-start gap-2">
          <div className="flex-1 min-w-0">
            <h1 className="text-lg font-semibold text-foreground truncate">
              {view.title}
            </h1>
            {view.description && (
              <p className="text-sm text-muted-foreground">{view.description}</p>
            )}
            {(view.subjects ?? []).length > 0 && (
              <div className="flex gap-1.5 mt-1.5">
                {view.subjects.map((sym) => (
                  <span
                    key={sym}
                    className="px-1.5 py-0.5 rounded bg-muted text-[10px] font-mono text-muted-foreground"
                  >
                    {sym}
                  </span>
                ))}
              </div>
            )}
          </div>
          {view.workflow && (
            <button
              data-testid="view-refresh"
              onClick={handleRefresh}
              disabled={refreshing}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
                transition-colors shrink-0 disabled:opacity-60
                ${refreshError ? 'text-destructive hover:bg-destructive/10' : 'text-foreground hover:bg-muted'}`}
              title={refreshError ? 'Refresh failed — retry' : 'Re-run this view’s workflow'}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`}
                strokeWidth={2}
              />
              {refreshError ? 'Failed' : 'Refresh'}
            </button>
          )}
          <button
            onClick={() => navigate(`/files/views/${slug}`)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium
              text-foreground hover:bg-muted transition-colors shrink-0"
            title="Edit the view JSON"
          >
            <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
            Edit
          </button>
        </div>

        {/* Automation (#157) — only when the view carries a workflow */}
        {view.workflow && (
          <AutomationPanel
            slug={slug}
            view={view}
            onRefresh={fetchView}
            onSaved={(next) => setView(next)}
          />
        )}

        {/* Blocks */}
        {(view.blocks ?? []).map((block, i) => (
          <BlockRenderer key={i} block={block} resolved={resolved[i]} />
        ))}
      </div>
    </div>
  );
}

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

function AutomationPanel({ slug, view, onRefresh, onSaved }) {
  const { workflow, last_run: lastRun } = view;
  const [open, setOpen] = useState(true);
  const [editing, setEditing] = useState(false);
  const [draftWorkflow, setDraftWorkflow] = useState(workflow);
  const [scheduleOptions, setScheduleOptions] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  const schedule = workflow.schedule ? humanizeSchedule(workflow.schedule) : null;
  const lastRunAt = lastRun?.completed_at ? fmtRunTime(lastRun.completed_at) : null;

  const setField = (key, value) => setDraftWorkflow((w) => ({ ...w, [key]: value }));

  useEffect(() => {
    // Option set for the schedule editor, single-sourced from the #176 validator.
    fetch(`${API_BASE}/api/settings/schedule-options`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then(setScheduleOptions)
      .catch(() => {});
  }, []);

  async function save() {
    setSaving(true);
    setSaveError(null);
    try {
      // PUT /api/files/views/{slug} is a full replace, not a patch — send the
      // whole view with the edited workflow so every persona field round-trips.
      const nextView = { ...view, workflow: draftWorkflow };
      const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextView),
      });
      if (!res.ok) {
        // The validator returns 422 {detail: "<field-named message>"} (#176);
        // surface it verbatim so the user sees which field was rejected.
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `HTTP ${res.status}`);
      }
      onSaved?.(await res.json());
      setEditing(false);
    } catch (err) {
      setSaveError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-lg border border-border bg-card">
      <div className="flex items-center justify-between px-4 py-2.5">
        <button
          onClick={() => setOpen((o) => !o)}
          className="flex items-center gap-1.5 text-sm font-medium text-foreground"
          aria-expanded={open}
        >
          <ChevronDown
            className={`h-4 w-4 transition-transform duration-fast ${open ? '' : '-rotate-90'}`}
            strokeWidth={2}
          />
          Automation
        </button>
        <Button variant="outline" size="sm" onClick={onRefresh}>
          <RefreshCw className="h-3.5 w-3.5" strokeWidth={2} />
          Refresh
        </Button>
      </div>

      {open && (
        <div className="px-4 pb-4 space-y-3 border-t border-border pt-3">
          {/* Schedule + last run */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {schedule && (
              <span className="flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5" strokeWidth={2} />
                {schedule}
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

          {/* Persona (read-only by default, fully editable on demand) */}
          {editing ? (
            <div className="space-y-4">
              {/* Agent / model / skills+instructions — the same composer
                  selectors the chat uses, backed by the workflow draft. */}
              <div className="space-y-1.5">
                <Label>Agent, model &amp; tools</Label>
                <CompositionChips
                  agent={draftWorkflow.agent_slug ?? null}
                  onAgentChange={(agentSlug) => setField('agent_slug', agentSlug)}
                  model={draftWorkflow.model ?? ''}
                  onModelChange={(id) => setField('model', id)}
                  skills={draftWorkflow.skill_slugs ?? []}
                  instructions={draftWorkflow.custom_instruction_slugs ?? []}
                  onToolsChange={(s, i) =>
                    setDraftWorkflow((w) => ({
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
                  value={draftWorkflow.prompt ?? ''}
                  onChange={(e) => setField('prompt', e.target.value)}
                  rows={5}
                  aria-label="Workflow prompt"
                />
              </div>

              {scheduleOptions && (
                <div className="space-y-1.5">
                  <Label>Schedule</Label>
                  <ScheduleEditor
                    value={draftWorkflow.schedule}
                    options={scheduleOptions}
                    onChange={(sched) => setField('schedule', sched)}
                    disabled={saving}
                  />
                </div>
              )}

              {saveError && (
                <p className="text-xs text-destructive">Save failed: {saveError}</p>
              )}
              <div className="flex gap-2">
                <Button size="sm" onClick={save} disabled={saving}>
                  {saving ? 'Saving…' : 'Save'}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setDraftWorkflow(workflow);
                    setSaveError(null);
                    setEditing(false);
                  }}
                  disabled={saving}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="space-y-2">
              <p className="text-sm text-foreground whitespace-pre-wrap">
                {workflow.prompt}
              </p>
              <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                <Pencil className="h-3.5 w-3.5" strokeWidth={2} />
                Configure
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

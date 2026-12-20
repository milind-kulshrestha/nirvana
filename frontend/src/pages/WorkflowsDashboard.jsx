import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CalendarClock, Play, Plus, RefreshCw, Trash2 } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import SlugDialog from '../components/workspace/SlugDialog';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { API_BASE } from '../config';
import { humanizeCronTrigger, humanizeSchedule, nextScheduleRun } from '../lib/schedule';

const RUN_POLL_MS = 1500;

// A new workflow needs a non-empty prompt to validate (#175). Seed a placeholder
// the user replaces on the workflow config page (/workflows/:slug), which edits
// prompt + schedule + persona — so this button doesn't duplicate that editor.
const STARTER_PROMPT = 'Describe what this workflow should do each time it runs.';

// A workflow currently only ever targets a View (Research/Briefing targets are
// a separate child, per #160 scope). Kept as a map so adding them later is a
// one-line change, not a refactor.
const TARGET_LABEL = { view: 'View' };

// run.status (started|completed|failed) → the word we surface + its token class.
const RUN_STATUS = {
  started: { label: 'Running', cls: 'text-primary' },
  completed: { label: 'Completed', cls: 'text-success' },
  failed: { label: 'Failed', cls: 'text-destructive' },
};

function ScheduleStatus({ hasSchedule }) {
  const cls = hasSchedule ? 'bg-success/10 text-success' : 'bg-muted text-muted-foreground';
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}>
      {hasSchedule ? 'scheduled' : 'manual'}
    </span>
  );
}

// Type badge config for system scheduler jobs.
const JOB_TYPE_BADGE = {
  agentic: { label: 'Agentic', cls: 'bg-primary/10 text-primary' },
  non_agentic: { label: 'Data Pipeline', cls: 'bg-muted text-muted-foreground' },
};

export default function WorkflowsDashboard() {
  const navigate = useNavigate();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null); // slug to delete
  const [deleting, setDeleting] = useState(false);
  const [deleteJobTarget, setDeleteJobTarget] = useState(null); // job id to delete
  const [deletingJob, setDeletingJob] = useState(false);
  // slug → { status, error, runId, lastRunAt } for runs started this session.
  const [runs, setRuns] = useState({});
  const pollTimers = useRef({});
  const [systemJobs, setSystemJobs] = useState([]);
  const [runningBriefing, setRunningBriefing] = useState(false);

  const fetchWorkflows = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/files/views`, { credentials: 'include' });
      const data = res.ok ? await res.json() : [];
      setRows((Array.isArray(data) ? data : []).filter((v) => v.workflow));
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchSystemJobs = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/scheduler/jobs`, { credentials: 'include' });
      const data = res.ok ? await res.json() : [];
      setSystemJobs((Array.isArray(data) ? data : []).filter((j) => !j.id.startsWith('view_workflow:')));
    } catch {
      setSystemJobs([]);
    }
  }, []);

  useEffect(() => {
    fetchWorkflows();
    fetchSystemJobs();
  }, [fetchWorkflows, fetchSystemJobs]);

  const runBriefingNow = useCallback(async () => {
    setRunningBriefing(true);
    try {
      await fetch(`${API_BASE}/api/briefing/run`, { method: 'POST', credentials: 'include' });
    } finally {
      setRunningBriefing(false);
    }
  }, []);

  // Clear any live poll timers on unmount.
  useEffect(() => {
    const timers = pollTimers.current;
    return () => Object.values(timers).forEach(clearTimeout);
  }, []);

  const pollRun = useCallback((slug, runId) => {
    (async () => {
      let run;
      try {
        const res = await fetch(`${API_BASE}/api/files/views/${slug}/run/${runId}`, {
          credentials: 'include',
        });
        run = res.ok ? await res.json() : null;
      } catch {
        run = null;
      }
      if (!run) return;
      setRuns((prev) => ({
        ...prev,
        [slug]: {
          status: run.status,
          error: run.error,
          runId,
          lastRunAt: run.completed_at || run.started_at || prev[slug]?.lastRunAt,
        },
      }));
      if (run.status === 'started') {
        pollTimers.current[slug] = setTimeout(() => pollRun(slug, runId), RUN_POLL_MS);
      }
    })();
  }, []);

  const runNow = useCallback(
    async (slug) => {
      setRuns((prev) => ({ ...prev, [slug]: { status: 'started', runId: null } }));
      let started;
      try {
        const res = await fetch(`${API_BASE}/api/files/views/${slug}/run`, {
          method: 'POST',
          credentials: 'include',
        });
        started = res.ok ? await res.json() : null;
      } catch {
        started = null;
      }
      if (!started?.run_id) {
        setRuns((prev) => ({ ...prev, [slug]: { status: 'failed', error: 'failed to start' } }));
        return;
      }
      pollTimers.current[slug] = setTimeout(() => pollRun(slug, started.run_id), RUN_POLL_MS);
    },
    [pollRun],
  );

  // Create a bare workflow view, then open its config page (/workflows/:slug) to
  const deleteJob = useCallback(async () => {
    if (!deleteJobTarget) return;
    setDeletingJob(true);
    try {
      await fetch(`${API_BASE}/api/scheduler/jobs/${deleteJobTarget}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      setSystemJobs((j) => j.filter((job) => job.id !== deleteJobTarget));
      setDeleteJobTarget(null);
    } finally {
      setDeletingJob(false);
    }
  }, [deleteJobTarget]);

  const deleteWorkflow = useCallback(async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await fetch(`${API_BASE}/api/files/views/${deleteTarget}`, {
        method: 'DELETE',
        credentials: 'include',
      });
      setRows((r) => r.filter((v) => v.slug !== deleteTarget));
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  }, [deleteTarget]);

  // set prompt + schedule + persona. SlugDialog surfaces any thrown error (e.g.
  // 409 slug-taken) and only closes on success.
  const createWorkflow = useCallback(
    async (slug) => {
      const res = await fetch(`${API_BASE}/api/files/views/${slug}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          payload: {
            schema_version: 1,
            title: slug,
            blocks: [],
            workflow: { prompt: STARTER_PROMPT },
          },
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `HTTP ${res.status}`);
      }
      navigate(`/workflows/${slug}`);
    },
    [navigate],
  );

  return (
    <div className="flex flex-col min-h-full">
      <div className="flex-1 overflow-auto">
        <div className="max-w-[1600px] mx-auto px-5 py-5 space-y-6">
          <PageHeader
            title="Workflows"
            subtitle="Scheduled agentic views and background data pipelines"
            actions={
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => { fetchWorkflows(); fetchSystemJobs(); }}
                  disabled={loading}
                  className="h-8 bg-card border-border/85 hover:bg-accent"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-primary' : ''}`} strokeWidth={1.75} />
                  Refresh
                </Button>
                <Button size="sm" onClick={() => setCreating(true)} className="h-8">
                  <Plus className="h-3.5 w-3.5" strokeWidth={2.25} />
                  New workflow
                </Button>
              </>
            }
          />

          {rows.length === 0 && !loading && (
            <div className="surface-card rounded-2xl text-center text-muted-foreground py-16 px-6 max-w-lg mx-auto">
              <div className="h-12 w-12 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center mx-auto mb-4">
                <CalendarClock className="h-5 w-5 text-primary" strokeWidth={1.75} />
              </div>
              <p className="text-sm font-semibold text-foreground">No scheduled workflows yet.</p>
              <p className="text-xs mt-1.5 leading-relaxed">
                Ask the agent in chat — e.g. “every Monday 6am, refresh my semis view” — and it
                writes the workflow for you.
              </p>
            </div>
          )}

          {rows.length > 0 && (
            <div>
              <h2 className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-2.5">
                View Workflows
              </h2>
            <div className="surface-card rounded-xl overflow-hidden">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border/80 bg-surface/50 text-left text-[10px] uppercase tracking-[0.08em] text-muted-foreground">
                    <th className="px-4 py-2.5 font-semibold">Name</th>
                    <th className="px-4 py-2.5 font-semibold">Target</th>
                    <th className="px-4 py-2.5 font-semibold">Schedule</th>
                    <th className="px-4 py-2.5 font-semibold">Last run</th>
                    <th className="px-4 py-2.5 font-semibold">Next run</th>
                    <th className="px-4 py-2.5 font-semibold">Status</th>
                    <th className="px-4 py-2.5 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/45">
                  {rows.map((v) => {
                    const wf = v.workflow || {};
                    const run = runs[v.slug];
                    const runInfo = run && RUN_STATUS[run.status];
                    const lastRunAt = run?.lastRunAt || v.last_run?.completed_at;
                    return (
                      <tr key={v.slug} className="hover:bg-accent/55 transition-colors">
                        <td className="px-4 py-3 text-[13px] font-semibold text-foreground">{v.name || v.title}</td>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center rounded-md bg-primary/15 ring-1 ring-inset ring-primary/25 px-2 py-0.5 text-[10.5px] font-mono font-semibold text-primary">
                            {TARGET_LABEL.view}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {humanizeSchedule(wf.schedule) || 'manual'}
                        </td>
                        <td className="px-4 py-3 font-mono tabular-nums text-[11px] text-muted-foreground">
                          {lastRunAt ? new Date(lastRunAt).toLocaleString() : '—'}
                        </td>
                        <td className="px-4 py-3 font-mono tabular-nums text-[11px] text-muted-foreground">
                          {nextScheduleRun(wf.schedule)?.toLocaleString() ?? '—'}
                        </td>
                        <td className="px-4 py-3">
                          {runInfo ? (
                            <span className={`text-xs font-mono font-semibold ${runInfo.cls}`}>
                              {runInfo.label}
                            </span>
                          ) : (
                            <ScheduleStatus hasSchedule={Boolean(wf.schedule)} />
                          )}
                        </td>
                        <td className="px-4 py-3 text-right whitespace-nowrap">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => runNow(v.slug)}
                            disabled={run?.status === 'started'}
                            className="h-7 text-xs"
                          >
                            <Play className="h-3.5 w-3.5 text-primary" strokeWidth={1.75} />
                            Run now
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => navigate(`/workflows/${v.slug}`)}
                            className="h-7 text-xs"
                          >
                            Edit
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setDeleteTarget(v.slug)}
                            className="h-7 text-muted-foreground hover:text-destructive"
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            </div>
          )}

          {systemJobs.length > 0 && (
            <div>
              <h2 className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-2.5">
                System Jobs
              </h2>
              <div className="surface-card rounded-xl overflow-hidden">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border/80 bg-surface/50 text-left text-[10px] uppercase tracking-[0.08em] text-muted-foreground">
                      <th className="px-4 py-2.5 font-semibold">Name</th>
                      <th className="px-4 py-2.5 font-semibold">Type</th>
                      <th className="px-4 py-2.5 font-semibold">Schedule</th>
                      <th className="px-4 py-2.5 font-semibold">Next run</th>
                      <th className="px-4 py-2.5 font-semibold text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/45">
                    {systemJobs.map((job) => {
                      const badge = JOB_TYPE_BADGE[job.type] || JOB_TYPE_BADGE.non_agentic;
                      const schedule =
                        humanizeCronTrigger(job.cron_fields) || (
                          <code className="text-xs font-mono">{job.trigger}</code>
                        );
                      return (
                        <tr key={job.id} className="hover:bg-accent/55 transition-colors">
                          <td className="px-4 py-3 text-[13px] font-semibold text-foreground">{job.name}</td>
                          <td className="px-4 py-3">
                            <span
                              className={`inline-flex items-center rounded-md px-2 py-0.5 text-[10.5px] font-mono font-semibold ${badge.cls}`}
                            >
                              {badge.label}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-muted-foreground">{schedule}</td>
                          <td className="px-4 py-3 font-mono tabular-nums text-[11px] text-muted-foreground">
                            {job.next_run_time
                              ? new Date(job.next_run_time).toLocaleString()
                              : '—'}
                          </td>
                          <td className="px-4 py-3 text-right whitespace-nowrap">
                            {job.id === 'daily_briefing' && (
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={runBriefingNow}
                                disabled={runningBriefing}
                                className="h-7 text-xs"
                              >
                                <Play className="h-3.5 w-3.5 text-primary" strokeWidth={1.75} />
                                Run now
                              </Button>
                            )}
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setDeleteJobTarget(job.id)}
                              className="h-7 text-muted-foreground hover:text-destructive"
                            >
                              <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>

      <SlugDialog
        open={creating}
        title="New workflow"
        description="Give it a slug, then set its prompt and schedule on the next screen."
        submitLabel="Create"
        onSubmit={createWorkflow}
        onClose={() => setCreating(false)}
      />

      <Dialog open={Boolean(deleteJobTarget)} onOpenChange={(open) => !open && setDeleteJobTarget(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Remove job?</DialogTitle>
            <DialogDescription>
              "{systemJobs.find((j) => j.id === deleteJobTarget)?.name || deleteJobTarget}" will be
              removed until the next restart.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setDeleteJobTarget(null)} disabled={deletingJob}>
              Cancel
            </Button>
            <Button variant="destructive" size="sm" onClick={deleteJob} disabled={deletingJob}>
              {deletingJob ? 'Removing…' : 'Remove'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(deleteTarget)} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete workflow?</DialogTitle>
            <DialogDescription>
              "{rows.find((v) => v.slug === deleteTarget)?.title || deleteTarget}" will be
              permanently deleted. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setDeleteTarget(null)} disabled={deleting}>
              Cancel
            </Button>
            <Button variant="destructive" size="sm" onClick={deleteWorkflow} disabled={deleting}>
              {deleting ? 'Deleting…' : 'Delete'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

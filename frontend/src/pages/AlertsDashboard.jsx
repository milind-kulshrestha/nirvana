import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bell, Plus, RefreshCw, Trash2, X, ShieldCheck, Zap, BellOff, Bot, Pause, Search, Sparkles } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import ConfirmDialog from '../components/ConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { API_BASE } from '../config';
import { selectedClasses } from '../lib/selectedState';
import useChatStore, { STATE_CHANGED_EVENT } from '../stores/chatStore';
import useLayoutStore from '../stores/layoutStore';

const STATUS_CLASSES = {
  armed: 'bg-success/15 text-success ring-1 ring-inset ring-success/25',
  triggered: 'bg-warning/15 text-warning ring-1 ring-inset ring-warning/25',
  disabled: 'bg-muted text-muted-foreground',
};

const STATUS_EDGE = {
  armed: 'bg-success',
  triggered: 'bg-warning',
  disabled: 'bg-muted-foreground/40',
};

function StatusBadge({ status }) {
  const cls = STATUS_CLASSES[status] || STATUS_CLASSES.disabled;
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-[10.5px] font-mono font-semibold uppercase tracking-wide ${cls}`}>
      {status}
    </span>
  );
}

function formatFired(iso) {
  if (!iso) return 'Never';
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function conditionSummary(alert, conditions) {
  const meta = conditions.find((c) => c.condition_type === alert.condition_type);
  const label = meta?.label || alert.condition_type;
  const parts = Object.entries(alert.params || {}).map(([k, v]) => `${k} ${v}`);
  return parts.length ? `${label} · ${parts.join(', ')}` : label;
}

function ParamFields({ schema, values, onChange }) {
  return (
    <>
      {Object.entries(schema || {}).map(([name, spec]) => (
        <label key={name} className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            {spec.label || name}
          </span>
          <Input
            name={name}
            type={spec.type === 'number' ? 'number' : 'text'}
            value={values[name] ?? ''}
            required={spec.required}
            onChange={(e) => onChange(name, e.target.value)}
            className="h-8 font-mono tabular-nums text-xs bg-surface/80"
          />
        </label>
      ))}
    </>
  );
}

function coerceParams(schema, raw) {
  const out = {};
  for (const [name, spec] of Object.entries(schema || {})) {
    const v = raw[name];
    if (v === undefined || v === '') continue;
    out[name] = spec.type === 'number' ? Number(v) : v;
  }
  return out;
}

function CreateForm({ conditions, onCancel, onSubmit }) {
  const [symbol, setSymbol] = useState('');
  const [conditionType, setConditionType] = useState(
    conditions[0]?.condition_type || '',
  );
  const [params, setParams] = useState({});
  const [repeat, setRepeat] = useState(false);
  const [message, setMessage] = useState('');
  const [onTrigger, setOnTrigger] = useState('notify');
  const [onTriggerPrompt, setOnTriggerPrompt] = useState('');
  const [onTriggerViewSlug, setOnTriggerViewSlug] = useState('');

  const schema = useMemo(
    () => conditions.find((c) => c.condition_type === conditionType)?.param_schema || {},
    [conditions, conditionType],
  );

  const submit = () => {
    onSubmit({
      symbol: symbol.trim().toUpperCase(),
      condition_type: conditionType,
      params: coerceParams(schema, params),
      repeat,
      message: message.trim() || null,
      on_trigger: onTrigger,
      on_trigger_prompt: onTrigger === 'investigate' ? (onTriggerPrompt.trim() || null) : null,
      on_trigger_view_slug: onTrigger === 'run_workflow' ? (onTriggerViewSlug.trim() || null) : null,
    });
  };

  return (
    <div className="surface-card rounded-xl p-4 mb-4 space-y-3.5 border-primary/35">
      <div className="flex items-center justify-between pb-2 border-b border-border/75">
        <h2 className="text-xs font-semibold uppercase tracking-[0.08em] text-foreground">
          New Alert Rule
        </h2>
        <button
          type="button"
          onClick={onCancel}
          className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent"
          aria-label="Cancel"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Symbol
          </span>
          <Input
            name="symbol"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            placeholder="AAPL"
            className="h-8 font-mono uppercase text-xs"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Condition
          </span>
          <select
            value={conditionType}
            onChange={(e) => {
              setConditionType(e.target.value);
              setParams({});
            }}
            className="h-8 rounded-lg border border-input bg-surface/80 px-2.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {conditions.map((c) => (
              <option key={c.condition_type} value={c.condition_type}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <ParamFields
          schema={schema}
          values={params}
          onChange={(name, value) => setParams((p) => ({ ...p, [name]: value }))}
        />
        <label className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Message (optional)
          </span>
          <Input
            name="message"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            className="h-8 text-xs"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            When Triggered
          </span>
          <select
            name="on_trigger"
            value={onTrigger}
            onChange={(e) => setOnTrigger(e.target.value)}
            className="h-8 rounded-lg border border-input bg-surface/80 px-2.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="notify">Notify in Companion Inbox</option>
            <option value="investigate">Auto-investigate with AI Agent</option>
            <option value="run_workflow">Trigger a Report Workflow</option>
          </select>
        </label>
        {onTrigger === 'investigate' && (
          <label className="flex flex-col gap-1.5 text-xs sm:col-span-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
              Investigation Focus (optional)
            </span>
            <Input
              name="on_trigger_prompt"
              value={onTriggerPrompt}
              onChange={(e) => setOnTriggerPrompt(e.target.value)}
              placeholder="e.g. Check datacenter headlines and compare against my thesis"
              className="h-8 text-xs"
            />
          </label>
        )}
        {onTrigger === 'run_workflow' && (
          <label className="flex flex-col gap-1.5 text-xs sm:col-span-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
              Target Workflow View Slug
            </span>
            <Input
              name="on_trigger_view_slug"
              value={onTriggerViewSlug}
              onChange={(e) => setOnTriggerViewSlug(e.target.value)}
              placeholder="e.g. daily-market-summary"
              className="h-8 font-mono text-xs"
            />
          </label>
        )}
      </div>
      <label className="flex items-center gap-2 text-xs text-foreground">
        <input
          type="checkbox"
          name="repeat"
          checked={repeat}
          onChange={(e) => setRepeat(e.target.checked)}
          className="h-4 w-4 accent-primary rounded"
        />
        Repeat (re-arm after firing)
      </label>
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" onClick={submit} disabled={!symbol.trim() || !conditionType}>
          Create
        </Button>
      </div>
    </div>
  );
}

function EditForm({ alert, conditions, onCancel, onSubmit }) {
  const schema = useMemo(
    () => conditions.find((c) => c.condition_type === alert.condition_type)?.param_schema || {},
    [conditions, alert.condition_type],
  );
  const [params, setParams] = useState(() => {
    const seed = {};
    for (const k of Object.keys(schema)) {
      if (alert.params?.[k] !== undefined) seed[k] = String(alert.params[k]);
    }
    return seed;
  });
  const [message, setMessage] = useState(alert.message || '');
  const [repeat, setRepeat] = useState(Boolean(alert.repeat));

  return (
    <div className="rounded-xl border border-primary/30 bg-primary/[0.06] p-3.5 mt-3 space-y-3">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <ParamFields
          schema={schema}
          values={params}
          onChange={(name, value) => setParams((p) => ({ ...p, [name]: value }))}
        />
        <label className="flex flex-col gap-1.5 text-xs">
          <span className="text-[10.5px] font-semibold uppercase tracking-[0.07em] text-muted-foreground">
            Message
          </span>
          <Input value={message} onChange={(e) => setMessage(e.target.value)} className="h-8 text-xs" />
        </label>
      </div>
      <label className="flex items-center gap-2 text-xs text-foreground">
        <input
          type="checkbox"
          checked={repeat}
          onChange={(e) => setRepeat(e.target.checked)}
          className="h-4 w-4 accent-primary rounded"
        />
        Repeat
      </label>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          size="sm"
          onClick={() =>
            onSubmit({ params: coerceParams(schema, params), message: message.trim() || null, repeat })
          }
        >
          Save
        </Button>
      </div>
    </div>
  );
}

export default function AlertsDashboard() {
  const [alerts, setAlerts] = useState([]);
  const [conditions, setConditions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [pendingDelete, setPendingDelete] = useState(null);
  const [statusFilter, setStatusFilter] = useState('all');
  const [symbolFilter, setSymbolFilter] = useState('');
  const sendMessage = useChatStore((s) => s.sendMessage);
  const openAgentDrawer = useLayoutStore((s) => s.openAgentDrawer);

  const fetchAlerts = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/alerts`, { credentials: 'include' });
      const data = res.ok ? await res.json() : { alerts: [] };
      setAlerts(data.alerts || []);
    } catch {
      setAlerts([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAlerts();
  }, [fetchAlerts]);

  useEffect(() => {
    const onStateChanged = (e) => {
      const resources = e?.detail?.resources || [];
      if (resources.length === 0 || resources.includes('alerts') || resources.includes('monitors')) {
        fetchAlerts();
      }
    };
    window.addEventListener(STATE_CHANGED_EVENT, onStateChanged);
    return () => window.removeEventListener(STATE_CHANGED_EVENT, onStateChanged);
  }, [fetchAlerts]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/alerts/conditions`, { credentials: 'include' });
        const data = res.ok ? await res.json() : { conditions: [] };
        if (!cancelled) setConditions(data.conditions || []);
      } catch {
        if (!cancelled) setConditions([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const createAlert = async (payload) => {
    await fetch(`${API_BASE}/api/alerts`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    setCreating(false);
    await fetchAlerts();
  };

  const patchAlert = async (id, body) => {
    await fetch(`${API_BASE}/api/alerts/${id}`, {
      method: 'PATCH',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    setEditingId(null);
    await fetchAlerts();
  };

  const deleteAlert = async (id) => {
    await fetch(`${API_BASE}/api/alerts/${id}`, {
      method: 'DELETE',
      credentials: 'include',
    });
    await fetchAlerts();
  };

  const armedCount = alerts.filter((a) => a.status === 'armed').length;
  const triggeredCount = alerts.filter((a) => a.status === 'triggered').length;
  const disabledCount = alerts.filter((a) => a.status === 'disabled').length;

  const filteredAlerts = useMemo(() => {
    const q = symbolFilter.trim().toLowerCase();
    return alerts.filter((a) => {
      if (statusFilter !== 'all' && a.status !== statusFilter) return false;
      if (q) {
        const hay = `${a.symbol || ''} ${a.message || ''} ${a.condition_type || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [alerts, statusFilter, symbolFilter]);

  return (
    <div className="flex flex-col min-h-full">
      <div className="flex-1 overflow-auto">
        <div className="max-w-5xl mx-auto px-5 py-5 space-y-4">
          <PageHeader
            title="Alerts"
            subtitle="Automated price, technical, and catalyst triggers delivered to your desktop"
            actions={
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    openAgentDrawer();
                    sendMessage(
                      'Review my portfolio and watchlists and suggest high-signal price or breaking-news alerts I should arm right now.',
                    );
                  }}
                  className="h-8 bg-card border-border/85 hover:bg-accent"
                >
                  <Sparkles className="h-3.5 w-3.5 text-primary" />
                  Suggest with AI
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={fetchAlerts}
                  disabled={loading}
                  className="h-8 bg-card border-border/85 hover:bg-accent"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-primary' : ''}`}
                    strokeWidth={1.75}
                  />
                  Refresh
                </Button>
                <Button size="sm" onClick={() => setCreating((v) => !v)} className="h-8">
                  <Plus className="h-3.5 w-3.5" strokeWidth={2.25} />
                  New Alert
                </Button>
              </>
            }
          />

          {/* Telemetry strip */}
          {alerts.length > 0 && (
            <div className="grid grid-cols-3 gap-3">
              <div className="surface-card rounded-xl px-4 py-3 flex items-center justify-between">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                    Armed
                  </div>
                  <div className="font-mono text-xl font-bold tabular-nums text-success mt-0.5">
                    {armedCount}
                  </div>
                </div>
                <div className="h-8 w-8 rounded-lg bg-success/15 text-success ring-1 ring-inset ring-success/25 flex items-center justify-center">
                  <ShieldCheck className="h-4 w-4" />
                </div>
              </div>
              <div className="surface-card rounded-xl px-4 py-3 flex items-center justify-between">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                    Triggered
                  </div>
                  <div className="font-mono text-xl font-bold tabular-nums text-warning mt-0.5">
                    {triggeredCount}
                  </div>
                </div>
                <div className="h-8 w-8 rounded-lg bg-warning/15 text-warning ring-1 ring-inset ring-warning/25 flex items-center justify-center">
                  <Zap className="h-4 w-4" />
                </div>
              </div>
              <div className="surface-card rounded-xl px-4 py-3 flex items-center justify-between">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                    Disabled
                  </div>
                  <div className="font-mono text-xl font-bold tabular-nums text-muted-foreground mt-0.5">
                    {disabledCount}
                  </div>
                </div>
                <div className="h-8 w-8 rounded-lg bg-muted text-muted-foreground flex items-center justify-center">
                  <BellOff className="h-4 w-4" />
                </div>
              </div>
            </div>
          )}

          {/* Filter Toolbar */}
          {alerts.length > 0 && (
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="inline-flex items-center rounded-lg bg-secondary/80 border border-border/80 p-0.5 gap-0.5">
                {[
                  { id: 'all', label: 'All', count: alerts.length },
                  { id: 'armed', label: 'Armed', count: armedCount },
                  { id: 'triggered', label: 'Triggered', count: triggeredCount },
                  { id: 'disabled', label: 'Disabled', count: disabledCount },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setStatusFilter(tab.id)}
                    aria-pressed={statusFilter === tab.id}
                    className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md text-xs font-medium transition-all ${
                      statusFilter === tab.id
                        ? `${selectedClasses} font-semibold shadow-sm`
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    <span>{tab.label}</span>
                    <span className="font-mono text-[10.5px] opacity-75 tabular-nums">{tab.count}</span>
                  </button>
                ))}
              </div>
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="search"
                  value={symbolFilter}
                  onChange={(e) => setSymbolFilter(e.target.value)}
                  placeholder="Filter alerts…"
                  className="h-8 w-44 pl-8 pr-7 rounded-lg bg-card border border-border/85 text-xs text-foreground placeholder:text-muted-foreground/75 focus:outline-none focus:ring-2 focus:ring-ring/50 focus:border-primary/60"
                />
                {symbolFilter && (
                  <button
                    type="button"
                    onClick={() => setSymbolFilter('')}
                    aria-label="Clear filter"
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>
          )}

          {creating && (
            <div className="animate-in fade-in slide-in-from-top-2 duration-150">
              <CreateForm
                conditions={conditions}
                onCancel={() => setCreating(false)}
                onSubmit={createAlert}
              />
            </div>
          )}

          {alerts.length === 0 && !loading && (
            <div className="surface-card rounded-2xl text-center py-16 px-6 max-w-lg mx-auto mt-6">
              <div className="h-12 w-12 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center mx-auto mb-4">
                <Bell className="h-5 w-5 text-primary" strokeWidth={1.75} />
              </div>
              <p className="text-sm font-medium text-foreground">No alerts yet. Create one to get notified on price moves.</p>
            </div>
          )}

          {alerts.length > 0 && filteredAlerts.length === 0 && (
            <div className="surface-card rounded-xl py-10 px-6 text-center text-xs text-muted-foreground">
              No alerts match the current filter.
            </div>
          )}

          <div className="space-y-2.5">
            {filteredAlerts.map((alert) => (
              <div
                key={alert.id}
                className="relative surface-card rounded-xl p-4 pl-5 overflow-hidden transition-colors hover:border-border"
              >
                <span
                  className={`absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full ${
                    STATUS_EDGE[alert.status] || STATUS_EDGE.disabled
                  }`}
                />
                <div className="flex items-center gap-3 flex-wrap">
                  <span className="font-mono text-sm font-bold text-foreground px-2 py-0.5 rounded-md bg-surface/80 border border-border/75">
                    {alert.symbol}
                  </span>
                  <StatusBadge status={alert.status} />
                  {alert.on_trigger === 'investigate' && (
                    <span className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-mono font-semibold uppercase tracking-wide bg-primary/15 text-primary ring-1 ring-inset ring-primary/30">
                      <Bot className="h-3 w-3" />
                      Auto-Investigate
                    </span>
                  )}
                  {alert.on_trigger === 'run_workflow' && (
                    <span className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-mono font-semibold uppercase tracking-wide bg-secondary text-foreground/80">
                      Workflow: {alert.on_trigger_view_slug}
                    </span>
                  )}
                  <span className="text-[13px] text-muted-foreground truncate">
                    {conditionSummary(alert, conditions)}
                  </span>
                  <div className="flex-1" />
                  <div className="flex items-center gap-1">
                    {alert.status === 'triggered' && (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            openAgentDrawer();
                            sendMessage(
                              `Investigate why my ${alert.symbol} alert (${alert.condition_type}) triggered${alert.message ? `: ${alert.message}` : ''}.`,
                            );
                          }}
                          className="h-7 text-xs border-primary/35 text-primary hover:bg-primary/10"
                        >
                          <Bot className="h-3 w-3" />
                          Investigate
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => patchAlert(alert.id, { rearm: true })}
                          className="h-7 text-xs"
                        >
                          Re-arm
                        </Button>
                      </>
                    )}
                    {alert.status === 'armed' && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => patchAlert(alert.id, { disable: true })}
                        className="h-7 text-xs"
                        title="Pause alert"
                      >
                        <Pause className="h-3 w-3" />
                        Pause
                      </Button>
                    )}
                    {alert.status === 'disabled' && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => patchAlert(alert.id, { rearm: true })}
                        className="h-7 text-xs"
                      >
                        Re-arm
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setEditingId((id) => (id === alert.id ? null : alert.id))}
                      className="h-7 text-xs"
                    >
                      Edit
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setPendingDelete(alert)}
                      className="h-7 text-xs text-destructive hover:text-destructive hover:bg-destructive/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                      Delete
                    </Button>
                  </div>
                </div>
                <div className="mt-2 flex items-center gap-4 text-[11px] font-mono text-muted-foreground flex-wrap">
                  <span>Last fired: {formatFired(alert.last_triggered_at)}</span>
                  {alert.repeat && (
                    <span className="px-1.5 py-0.5 rounded bg-secondary text-foreground/80">
                      Repeats
                    </span>
                  )}
                  {alert.message && (
                    <span className="font-sans italic truncate text-muted-foreground/90">
                      “{alert.message}”
                    </span>
                  )}
                </div>
                {editingId === alert.id && (
                  <EditForm
                    alert={alert}
                    conditions={conditions}
                    onCancel={() => setEditingId(null)}
                    onSubmit={(body) => patchAlert(alert.id, body)}
                  />
                )}
              </div>
            ))}
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={pendingDelete !== null}
        onOpenChange={(o) => !o && setPendingDelete(null)}
        title="Delete alert?"
        description={
          pendingDelete
            ? `This removes the ${pendingDelete.symbol} alert. This can't be undone.`
            : ''
        }
        onConfirm={() => deleteAlert(pendingDelete.id)}
      />
    </div>
  );
}

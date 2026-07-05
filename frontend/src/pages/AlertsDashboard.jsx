import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bell, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import ConfirmDialog from '../components/ConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { API_BASE } from '../config';

// status → semantic token classes for the row badge.
const STATUS_CLASSES = {
  armed: 'bg-success/10 text-success',
  triggered: 'bg-warning/10 text-warning',
  disabled: 'bg-muted text-muted-foreground',
};

function StatusBadge({ status }) {
  const cls = STATUS_CLASSES[status] || STATUS_CLASSES.disabled;
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium capitalize ${cls}`}>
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

// A short human summary of a condition + its params for the row.
function conditionSummary(alert, conditions) {
  const meta = conditions.find((c) => c.condition_type === alert.condition_type);
  const label = meta?.label || alert.condition_type;
  const parts = Object.entries(alert.params || {}).map(([k, v]) => `${k} ${v}`);
  return parts.length ? `${label} · ${parts.join(', ')}` : label;
}

// Renders the param inputs declared by a condition's param_schema.
function ParamFields({ schema, values, onChange }) {
  return (
    <>
      {Object.entries(schema || {}).map(([name, spec]) => (
        <label key={name} className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground">{spec.label || name}</span>
          <Input
            name={name}
            type={spec.type === 'number' ? 'number' : 'text'}
            value={values[name] ?? ''}
            required={spec.required}
            onChange={(e) => onChange(name, e.target.value)}
            className="h-8"
          />
        </label>
      ))}
    </>
  );
}

// Coerce raw string param values to the types the schema declares.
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
    });
  };

  return (
    <div className="rounded-lg border border-border bg-card p-4 mb-4 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-foreground">New alert</h2>
        <button
          onClick={onCancel}
          className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted"
          aria-label="Cancel"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground">Symbol</span>
          <Input
            name="symbol"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            placeholder="AAPL"
            className="h-8"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground">Condition</span>
          <select
            value={conditionType}
            onChange={(e) => {
              setConditionType(e.target.value);
              setParams({});
            }}
            className="h-8 rounded-md border border-border bg-background px-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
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
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground">Message (optional)</span>
          <Input
            name="message"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            className="h-8"
          />
        </label>
      </div>
      <label className="flex items-center gap-2 text-sm text-foreground">
        <input
          type="checkbox"
          name="repeat"
          checked={repeat}
          onChange={(e) => setRepeat(e.target.checked)}
          className="h-4 w-4 accent-primary"
        />
        Repeat (re-arm after firing)
      </label>
      <div className="flex justify-end gap-2">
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

// Inline editor for an existing alert's params/message/repeat.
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
    <div className="rounded-md border border-primary/30 bg-primary/5 p-3 mt-2 space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <ParamFields
          schema={schema}
          values={params}
          onChange={(name, value) => setParams((p) => ({ ...p, [name]: value }))}
        />
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground">Message</span>
          <Input value={message} onChange={(e) => setMessage(e.target.value)} className="h-8" />
        </label>
      </div>
      <label className="flex items-center gap-2 text-sm text-foreground">
        <input
          type="checkbox"
          checked={repeat}
          onChange={(e) => setRepeat(e.target.checked)}
          className="h-4 w-4 accent-primary"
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
  const [pendingDelete, setPendingDelete] = useState(null); // alert awaiting delete confirm (#116)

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

  return (
    <div className="flex flex-col h-screen bg-background">
      <div className="flex-1 overflow-auto">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <PageHeader
            title="Alerts"
            actions={
              <>
                <Button variant="outline" size="sm" onClick={fetchAlerts} disabled={loading}>
                  <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} strokeWidth={1.75} />
                  Refresh
                </Button>
                <Button size="sm" onClick={() => setCreating((v) => !v)}>
                  <Plus className="h-4 w-4" strokeWidth={2} />
                  New Alert
                </Button>
              </>
            }
          />
        {/* P3 (#114): ease the form open (180ms) instead of popping it in and
            shoving the list down. Mounted on demand so its condition schema
            initializes from loaded data. */}
        {creating && (
          <div className="animate-in fade-in slide-in-from-top-2 duration-[180ms] ease-[cubic-bezier(0.4,0,0.2,1)]">
            <CreateForm
              conditions={conditions}
              onCancel={() => setCreating(false)}
              onSubmit={createAlert}
            />
          </div>
        )}

        {alerts.length === 0 && !loading && (
          <div className="text-center text-muted-foreground py-16">
            <Bell className="h-8 w-8 mx-auto mb-3 opacity-40" strokeWidth={1.5} />
            <p className="text-sm">No alerts yet. Create one to get notified on price moves.</p>
          </div>
        )}

        <div className="space-y-3 max-w-3xl">
          {alerts.map((alert) => (
            <div key={alert.id} className="rounded-lg border border-border bg-card p-4">
              <div className="flex items-center gap-3">
                <span className="font-mono text-sm font-semibold text-foreground">{alert.symbol}</span>
                <StatusBadge status={alert.status} />
                <span className="text-sm text-muted-foreground truncate">
                  {conditionSummary(alert, conditions)}
                </span>
                <div className="flex-1" />
                {alert.status === 'triggered' && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => patchAlert(alert.id, { rearm: true })}
                  >
                    Re-arm
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setEditingId((id) => (id === alert.id ? null : alert.id))}
                >
                  Edit
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setPendingDelete(alert)}
                  className="text-destructive hover:text-destructive"
                >
                  <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                  Delete
                </Button>
              </div>
              <div className="mt-2 flex items-center gap-4 text-xs text-muted-foreground">
                <span>Last fired: {formatFired(alert.last_triggered_at)}</span>
                {alert.repeat && <span>Repeats</span>}
                {alert.message && <span className="italic truncate">“{alert.message}”</span>}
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
        description={pendingDelete ? `This removes the ${pendingDelete.symbol} alert. This can't be undone.` : ''}
        onConfirm={() => deleteAlert(pendingDelete.id)}
      />
    </div>
  );
}

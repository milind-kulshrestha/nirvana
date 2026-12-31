import { useEffect, useState } from 'react';
import {
  Plus,
  Trash2,
  ArrowUp,
  ArrowDown,
  CheckCircle2,
  XCircle,
  Loader2,
  Plug,
  KeyRound,
  Unlink,
} from 'lucide-react';
import { Button } from '../ui/button';
import { API_BASE } from '../../config';

const KNOWN_MARKET_PROVIDERS = ['yfinance', 'sec_edgar'];

export function hasVisualEditor(kind, slug) {
  if (kind === 'mcp-servers') return true;
  if (kind === 'config') {
    return [
      'models',
      'api-configs',
      'financial-data',
      'market-internals',
      'news-feeds',
      'permissions',
      'hooks',
    ].includes(slug);
  }
  return false;
}

function SectionCard({ title, description, children }) {
  return (
    <section className="rounded-xl border border-border bg-card/70 p-4 space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        {description && (
          <p className="text-xs text-muted-foreground mt-0.5">{description}</p>
        )}
      </div>
      {children}
    </section>
  );
}

function ToggleSwitch({ checked, onChange, label }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={`inline-flex items-center gap-2 text-xs font-medium ${
        checked ? 'text-foreground' : 'text-muted-foreground'
      }`}
    >
      <span
        className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
          checked ? 'bg-primary' : 'bg-muted-foreground/30'
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 transform rounded-full bg-background transition-transform ${
            checked ? 'translate-x-4' : 'translate-x-1'
          }`}
        />
      </span>
      {label && <span>{label}</span>}
    </button>
  );
}

// ---------------------------------------------------------------------------
// 1. Models Config Editor (config/models.json)
// ---------------------------------------------------------------------------

function ModelsVisualEditor({ data, onChange }) {
  const models = Array.isArray(data.models) ? data.models : [];
  const [newModel, setNewModel] = useState({
    id: '',
    display_name: '',
    provider: 'openrouter',
    config_key: 'openrouter_api_key',
    base_url: '',
    context_window: '',
  });

  const updateModel = (idx, patch) => {
    const next = models.map((m, i) => (i === idx ? { ...m, ...patch } : m));
    onChange({ ...data, models: next });
  };

  const removeModel = (idx) => {
    const next = models.filter((_, i) => i !== idx);
    onChange({ ...data, models: next });
  };

  const addModel = () => {
    const id = newModel.id.trim();
    const display = newModel.display_name.trim() || id;
    if (!id) return;
    const entry = {
      id,
      display_name: display,
      provider: newModel.provider.trim() || 'openrouter',
      config_key: newModel.config_key.trim() || 'openrouter_api_key',
      enabled: true,
    };
    if (newModel.base_url.trim()) entry.base_url = newModel.base_url.trim();
    const cw = parseInt(newModel.context_window, 10);
    if (!Number.isNaN(cw) && cw > 0) entry.context_window = cw;
    onChange({ ...data, models: [...models, entry] });
    setNewModel({
      id: '',
      display_name: '',
      provider: 'openrouter',
      config_key: 'openrouter_api_key',
      base_url: '',
      context_window: '',
    });
  };

  const enabledModels = models.filter((m) => m.enabled !== false);

  return (
    <div className="space-y-4">
      <SectionCard
        title="Default Model Selection"
        description="Choose the default model for new conversations and the lightweight model used for background memory extraction."
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground font-medium">Default model</span>
            <select
              value={data.default_model || ''}
              onChange={(e) => onChange({ ...data, default_model: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            >
              {enabledModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name} ({m.id})
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground font-medium">
              Memory extraction model
            </span>
            <select
              value={data.memory_extraction_model || ''}
              onChange={(e) =>
                onChange({ ...data, memory_extraction_model: e.target.value })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            >
              {enabledModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name} ({m.id})
                </option>
              ))}
            </select>
          </label>
        </div>
      </SectionCard>

      <SectionCard
        title={`Runnable Models (${enabledModels.length}/${models.length} enabled)`}
        description="Disable or delete models to remove them from the model picker and agent harness."
      >
        <div className="space-y-2">
          {models.map((m, idx) => (
            <div
              key={`${m.id}-${idx}`}
              className="flex flex-wrap items-center gap-2 rounded-lg border border-border/80 bg-background/60 px-3 py-2 text-xs"
            >
              <ToggleSwitch
                checked={m.enabled !== false}
                onChange={(val) => updateModel(idx, { enabled: val })}
              />
              <div className="flex-1 min-w-[200px]">
                <div className="font-medium text-foreground">{m.display_name}</div>
                <div className="font-mono text-[11px] text-muted-foreground truncate">
                  {m.id}
                </div>
              </div>
              <span className="px-2 py-0.5 rounded bg-muted font-mono text-[11px] text-muted-foreground">
                {m.provider}
              </span>
              <span className="px-2 py-0.5 rounded bg-muted font-mono text-[11px] text-muted-foreground">
                {m.config_key}
              </span>
              <button
                type="button"
                onClick={() => removeModel(idx)}
                disabled={models.length <= 1}
                className="p-1 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10 disabled:opacity-30"
                title="Remove model"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>

        <div className="pt-2 border-t border-border/70 space-y-2">
          <div className="text-xs font-medium text-muted-foreground">Add model</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
            <input
              value={newModel.id}
              onChange={(e) => setNewModel({ ...newModel, id: e.target.value })}
              placeholder="openrouter/anthropic/claude-..."
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
            <input
              value={newModel.display_name}
              onChange={(e) =>
                setNewModel({ ...newModel, display_name: e.target.value })
              }
              placeholder="Display name"
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs"
            />
            <input
              value={newModel.provider}
              onChange={(e) =>
                setNewModel({ ...newModel, provider: e.target.value })
              }
              placeholder="provider (openrouter/openai/...)"
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
            <input
              value={newModel.config_key}
              onChange={(e) =>
                setNewModel({ ...newModel, config_key: e.target.value })
              }
              placeholder="config_key (openrouter_api_key)"
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-center">
            <input
              value={newModel.base_url}
              onChange={(e) =>
                setNewModel({ ...newModel, base_url: e.target.value })
              }
              placeholder="Optional base_url (e.g. Ollama/vLLM)"
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
            <input
              value={newModel.context_window}
              onChange={(e) =>
                setNewModel({ ...newModel, context_window: e.target.value })
              }
              placeholder="Optional context_window (e.g. 200000)"
              type="number"
              className="px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
            <Button type="button" size="sm" variant="secondary" onClick={addModel}>
              <Plus className="h-3.5 w-3.5 mr-1" />
              Add Model
            </Button>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. API Configs Editor (config/api-configs.json)
// ---------------------------------------------------------------------------

function ApiConfigsVisualEditor({ data, onChange }) {
  const llm = data.llm_providers || {};
  const providers = data.data_providers || {};
  const runtime = data.runtime || {};

  const updateSection = (sec, key, value) => {
    onChange({
      ...data,
      [sec]: { ...(data[sec] || {}), [key]: value },
    });
  };

  const renderKeyRows = (section, obj) => (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      {Object.entries(obj).map(([key, val]) => {
        const configured = Boolean(val);
        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-mono text-foreground">{key}</span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                  configured
                    ? 'bg-emerald-500/15 text-emerald-500'
                    : 'bg-muted text-muted-foreground'
                }`}
              >
                {configured ? 'Configured' : 'Not set'}
              </span>
            </div>
            <div className="flex gap-1.5">
              <input
                type="text"
                value={val || ''}
                onChange={(e) => updateSection(section, key, e.target.value)}
                placeholder="Paste new key or leave masked to keep"
                className="flex-1 px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
              {configured && (
                <button
                  type="button"
                  onClick={() => updateSection(section, key, '')}
                  className="px-2 rounded-md border border-border text-xs text-muted-foreground hover:text-destructive"
                  title="Clear key"
                >
                  Clear
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );

  return (
    <div className="space-y-4">
      <SectionCard
        title="LLM Provider Keys"
        description="Existing keys are shown masked. Leave a masked value unchanged to keep the stored secret, paste a new key to replace it, or click Clear."
      >
        {renderKeyRows('llm_providers', llm)}
      </SectionCard>

      <SectionCard
        title="Financial & Research Data Keys"
        description="API credentials for FRED macro data, Exa web search, Tavily, and Kalshi prediction markets."
      >
        {renderKeyRows('data_providers', providers)}
      </SectionCard>

      <SectionCard
        title="Runtime Behavior"
        description="Background refresh cadence and agent turn log verbosity."
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-center">
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Refresh interval (min)</span>
            <input
              type="number"
              min={1}
              value={runtime.refresh_interval_minutes ?? 15}
              onChange={(e) =>
                updateSection(
                  'runtime',
                  'refresh_interval_minutes',
                  Math.max(1, parseInt(e.target.value || '15', 10)),
                )
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Log level</span>
            <select
              value={runtime.log_level || 'detailed'}
              onChange={(e) => updateSection('runtime', 'log_level', e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs"
            >
              <option value="detailed">detailed</option>
              <option value="compact">compact</option>
            </select>
          </label>
          <div className="pt-4">
            <ToggleSwitch
              checked={Boolean(runtime.market_hours_only)}
              onChange={(v) => updateSection('runtime', 'market_hours_only', v)}
              label="Market hours only"
            />
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 3. Financial Data Hierarchy Editor (config/financial-data.json)
// ---------------------------------------------------------------------------

function FinancialDataVisualEditor({ data, onChange }) {
  const chains = data.provider_chain || {};
  const sources = data.sources || {};
  const ttls = data.cache_ttls_seconds || {};
  const [newProviderByOp, setNewProviderByOp] = useState({});

  const updateChain = (op, nextList) => {
    onChange({
      ...data,
      provider_chain: { ...chains, [op]: nextList },
    });
  };

  const moveProvider = (op, idx, delta) => {
    const list = [...(chains[op] || [])];
    const target = idx + delta;
    if (target < 0 || target >= list.length) return;
    [list[idx], list[target]] = [list[target], list[idx]];
    updateChain(op, list);
  };

  const removeProvider = (op, idx) => {
    const list = (chains[op] || []).filter((_, i) => i !== idx);
    updateChain(op, list);
  };

  const addProvider = (op) => {
    const val = (newProviderByOp[op] || '').trim();
    if (!val) return;
    const list = chains[op] || [];
    if (!list.includes(val)) {
      updateChain(op, [...list, val]);
    }
    setNewProviderByOp((s) => ({ ...s, [op]: '' }));
  };

  const updateSource = (name, patch) => {
    onChange({
      ...data,
      sources: {
        ...sources,
        [name]: { ...(sources[name] || {}), ...patch },
      },
    });
  };

  const updateTtl = (op, val) => {
    onChange({
      ...data,
      cache_ttls_seconds: {
        ...ttls,
        [op]: Math.max(0, parseInt(val || '0', 10) || 0),
      },
    });
  };

  return (
    <div className="space-y-4">
      <SectionCard
        title="Data Sources (Enable / Disable)"
        description="Control which financial data sources are active across quotes, filings, macro series, web research, and news wires."
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {Object.entries(sources).map(([name, cfg]) => (
            <div
              key={name}
              className="rounded-lg border border-border/80 bg-background/60 p-3 flex items-start justify-between gap-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-foreground">
                    {name}
                  </span>
                  {cfg.role && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-muted text-muted-foreground font-mono">
                      {cfg.role}
                    </span>
                  )}
                </div>
                {cfg.description && (
                  <p className="text-[11px] text-muted-foreground mt-1">
                    {cfg.description}
                  </p>
                )}
              </div>
              <ToggleSwitch
                checked={cfg.enabled !== false}
                onChange={(v) => updateSource(name, { enabled: v })}
              />
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard
        title="Provider Fallback Hierarchy (per Operation)"
        description="Providers are tried in priority order from left/top to bottom. If a primary provider fails or returns empty, Nirvana falls back to the next enabled provider."
      >
        <div className="space-y-2.5">
          {Object.entries(chains).map(([op, list]) => (
            <div
              key={op}
              className="rounded-lg border border-border/80 bg-background/60 px-3 py-2 flex flex-wrap items-center gap-2"
            >
              <span className="w-36 font-mono text-xs font-medium text-foreground shrink-0">
                {op}
              </span>
              <div className="flex-1 flex flex-wrap items-center gap-1.5 min-w-[200px]">
                {(list || []).map((prov, idx) => (
                  <span
                    key={`${prov}-${idx}`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-border bg-card text-xs font-mono"
                  >
                    <span className="text-[10px] text-muted-foreground">{idx + 1}.</span>
                    <span>{prov}</span>
                    <button
                      type="button"
                      onClick={() => moveProvider(op, idx, -1)}
                      disabled={idx === 0}
                      className="p-0.5 text-muted-foreground hover:text-foreground disabled:opacity-25"
                      title="Higher priority"
                    >
                      <ArrowUp className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveProvider(op, idx, 1)}
                      disabled={idx === list.length - 1}
                      className="p-0.5 text-muted-foreground hover:text-foreground disabled:opacity-25"
                      title="Lower priority"
                    >
                      <ArrowDown className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeProvider(op, idx)}
                      className="p-0.5 text-muted-foreground hover:text-destructive"
                      title="Remove from chain"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </span>
                ))}
                {(list || []).length === 0 && (
                  <span className="text-xs italic text-muted-foreground">
                    no providers
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1">
                <select
                  value={newProviderByOp[op] || ''}
                  onChange={(e) =>
                    setNewProviderByOp((s) => ({ ...s, [op]: e.target.value }))
                  }
                  className="px-2 py-1 rounded border border-border bg-background text-xs font-mono"
                >
                  <option value="">+ provider</option>
                  {KNOWN_MARKET_PROVIDERS.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-7 px-2"
                  onClick={() => addProvider(op)}
                >
                  Add
                </Button>
              </div>
            </div>
          ))}
        </div>
      </SectionCard>

      <SectionCard
        title="Cache TTLs (seconds)"
        description="Freshness window before cached market and macro data is marked stale and re-fetched."
      >
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2.5">
          {Object.entries(ttls).map(([op, secs]) => (
            <label key={op} className="space-y-1 text-xs">
              <span className="font-mono text-muted-foreground">{op}</span>
              <input
                type="number"
                min={0}
                value={secs}
                onChange={(e) => updateTtl(op, e.target.value)}
                className="w-full px-2 py-1 rounded-md border border-border bg-background text-xs font-mono"
              />
            </label>
          ))}
        </div>
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 4. Permissions Visual Editor (config/permissions.json)
// ---------------------------------------------------------------------------

function PermissionsVisualEditor({ data, onChange }) {
  const [allowInput, setAllowInput] = useState('');
  const [denyInput, setDenyInput] = useState('');

  const addPattern = (bucket, val, clear) => {
    const clean = val.trim();
    if (!clean) return;
    const list = Array.isArray(data[bucket]) ? data[bucket] : [];
    if (!list.includes(clean)) {
      onChange({ ...data, [bucket]: [...list, clean] });
    }
    clear('');
  };

  const removePattern = (bucket, pat) => {
    onChange({
      ...data,
      [bucket]: (data[bucket] || []).filter((x) => x !== pat),
    });
  };

  const renderBucket = (bucket, title, desc, inputVal, setInputVal) => (
    <SectionCard title={title} description={desc}>
      <div className="flex flex-wrap gap-1.5">
        {(data[bucket] || []).map((pat) => (
          <span
            key={pat}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-border bg-background text-xs font-mono"
          >
            <span>{pat}</span>
            <button
              type="button"
              onClick={() => removePattern(bucket, pat)}
              className="text-muted-foreground hover:text-destructive"
            >
              ×
            </button>
          </span>
        ))}
        {(data[bucket] || []).length === 0 && (
          <span className="text-xs italic text-muted-foreground">No rules</span>
        )}
      </div>
      <div className="flex gap-2">
        <input
          value={inputVal}
          onChange={(e) => setInputVal(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              addPattern(bucket, inputVal, setInputVal);
            }
          }}
          placeholder="Tool name or wildcard (e.g. mcp__*, execute_python)"
          className="flex-1 px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
        />
        <Button
          type="button"
          size="sm"
          variant="secondary"
          onClick={() => addPattern(bucket, inputVal, setInputVal)}
        >
          Add
        </Button>
      </div>
    </SectionCard>
  );

  return (
    <div className="space-y-4">
      {renderBucket(
        'allow',
        'Auto-Allow Patterns',
        'Tools matching these wildcard patterns run without confirmation.',
        allowInput,
        setAllowInput,
      )}
      {renderBucket(
        'deny',
        'Deny Patterns (Highest Priority)',
        'Tools matching these wildcard patterns are blocked and omitted from system prompts.',
        denyInput,
        setDenyInput,
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 5. Hooks Visual Editor (config/hooks.json)
// ---------------------------------------------------------------------------

function HooksVisualEditor({ data, onChange }) {
  const events = ['session_start', 'pre_tool_use', 'post_tool_use', 'pre_compaction'];

  const addHook = (ev) => {
    const list = Array.isArray(data[ev]) ? data[ev] : [];
    onChange({
      ...data,
      [ev]: [...list, { matcher: '*', command: '', timeout: 5 }],
    });
  };

  const updateHook = (ev, idx, patch) => {
    const list = (data[ev] || []).map((item, i) =>
      i === idx ? { ...item, ...patch } : item,
    );
    onChange({ ...data, [ev]: list });
  };

  const removeHook = (ev, idx) => {
    const list = (data[ev] || []).filter((_, i) => i !== idx);
    onChange({ ...data, [ev]: list });
  };

  return (
    <div className="space-y-4">
      {events.map((ev) => (
        <SectionCard
          key={ev}
          title={ev}
          description="Shell commands invoked at this harness lifecycle point (exit code 2 on pre_tool_use blocks the tool call)."
        >
          <div className="space-y-2">
            {(data[ev] || []).map((entry, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 md:grid-cols-[180px_1fr_90px_32px] gap-2 items-center"
              >
                <input
                  value={entry.matcher ?? '*'}
                  onChange={(e) => updateHook(ev, idx, { matcher: e.target.value })}
                  placeholder="Regex matcher (*)"
                  className="px-2 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
                />
                <input
                  value={
                    Array.isArray(entry.command)
                      ? entry.command.join(' ')
                      : entry.command || ''
                  }
                  onChange={(e) => updateHook(ev, idx, { command: e.target.value })}
                  placeholder="Shell command"
                  className="px-2 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
                />
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={entry.timeout ?? 5}
                  onChange={(e) =>
                    updateHook(ev, idx, { timeout: Number(e.target.value) || 5 })
                  }
                  className="px-2 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
                />
                <button
                  type="button"
                  onClick={() => removeHook(ev, idx)}
                  className="p-1.5 rounded text-muted-foreground hover:text-destructive"
                  title="Remove hook"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => addHook(ev)}
            >
              <Plus className="h-3.5 w-3.5 mr-1" />
              Add {ev} hook
            </Button>
          </div>
        </SectionCard>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 6. News Feeds Visual Editor (config/news-feeds.json)
// ---------------------------------------------------------------------------

function NewsFeedsVisualEditor({ data, onChange }) {
  const feeds = Array.isArray(data.feeds) ? data.feeds : [];

  const updateFeed = (idx, patch) => {
    onChange({
      ...data,
      feeds: feeds.map((f, i) => (i === idx ? { ...f, ...patch } : f)),
    });
  };

  const addFeed = () => {
    onChange({
      ...data,
      feeds: [...feeds, { name: '', url: '', category: 'markets' }],
    });
  };

  const removeFeed = (idx) => {
    onChange({ ...data, feeds: feeds.filter((_, i) => i !== idx) });
  };

  return (
    <div className="space-y-4">
      <SectionCard title="Feed Limits">
        <div className="grid grid-cols-2 gap-3">
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Lookback hours</span>
            <input
              type="number"
              min={1}
              value={data.lookback_hours ?? 36}
              onChange={(e) =>
                onChange({
                  ...data,
                  lookback_hours: Math.max(1, parseInt(e.target.value || '36', 10)),
                })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Max items per feed</span>
            <input
              type="number"
              min={1}
              value={data.max_items_per_feed ?? 25}
              onChange={(e) =>
                onChange({
                  ...data,
                  max_items_per_feed: Math.max(1, parseInt(e.target.value || '25', 10)),
                })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
        </div>
      </SectionCard>

      <SectionCard title={`RSS Feeds (${feeds.length})`}>
        <div className="space-y-2">
          {feeds.map((f, idx) => (
            <div
              key={idx}
              className="grid grid-cols-1 md:grid-cols-[180px_1fr_110px_32px] gap-2 items-center"
            >
              <input
                value={f.name || ''}
                onChange={(e) => updateFeed(idx, { name: e.target.value })}
                placeholder="Feed name"
                className="px-2 py-1.5 rounded-md border border-border bg-background text-xs"
              />
              <input
                value={f.url || ''}
                onChange={(e) => updateFeed(idx, { url: e.target.value })}
                placeholder="https://..."
                className="px-2 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
              <input
                value={f.category || ''}
                onChange={(e) => updateFeed(idx, { category: e.target.value })}
                placeholder="category"
                className="px-2 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
              <button
                type="button"
                onClick={() => removeFeed(idx)}
                className="p-1.5 rounded text-muted-foreground hover:text-destructive"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
          <Button type="button" size="sm" variant="secondary" onClick={addFeed}>
            <Plus className="h-3.5 w-3.5 mr-1" />
            Add Feed
          </Button>
        </div>
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 7. Market Internals Visual Editor (config/market-internals.json)
// ---------------------------------------------------------------------------

function MarketInternalsVisualEditor({ data, onChange }) {
  const symbols = data.symbols || {};
  const weights = data.weights || {};
  const bands = data.bands || { risk_on: 60, risk_off: 40 };

  return (
    <div className="space-y-4">
      <SectionCard
        title="Regime Symbols"
        description="Market index and yield tickers feeding the regime composite."
      >
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Object.entries(symbols).map(([k, v]) => (
            <label key={k} className="space-y-1 text-xs">
              <span className="font-mono text-muted-foreground">{k}</span>
              <input
                value={v || ''}
                onChange={(e) =>
                  onChange({
                    ...data,
                    symbols: { ...symbols, [k]: e.target.value },
                  })
                }
                className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
            </label>
          ))}
        </div>
      </SectionCard>

      <SectionCard
        title="Component Weights & Regime Bands"
        description="Relative weights for the 0–100 market internals composite."
      >
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {Object.entries(weights).map(([k, v]) => (
            <label key={k} className="space-y-1 text-xs">
              <span className="font-mono text-muted-foreground">{k}</span>
              <input
                type="number"
                min={0}
                value={v}
                onChange={(e) =>
                  onChange({
                    ...data,
                    weights: { ...weights, [k]: Number(e.target.value) || 0 },
                  })
                }
                className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
            </label>
          ))}
        </div>
        <div className="grid grid-cols-3 gap-3 pt-2 border-t border-border/60">
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Risk-on threshold</span>
            <input
              type="number"
              value={bands.risk_on ?? 60}
              onChange={(e) =>
                onChange({
                  ...data,
                  bands: { ...bands, risk_on: Number(e.target.value) || 60 },
                })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Risk-off threshold</span>
            <input
              type="number"
              value={bands.risk_off ?? 40}
              onChange={(e) =>
                onChange({
                  ...data,
                  bands: { ...bands, risk_off: Number(e.target.value) || 40 },
                })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Breadth min symbols</span>
            <input
              type="number"
              min={1}
              value={data.breadth_min_symbols ?? 3}
              onChange={(e) =>
                onChange({
                  ...data,
                  breadth_min_symbols: Math.max(
                    1,
                    parseInt(e.target.value || '3', 10),
                  ),
                })
              }
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
        </div>
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 8. MCP Server Visual Editor (mcp-servers/<slug>.json)
// ---------------------------------------------------------------------------

function McpServerVisualEditor({ slug, data, onChange }) {
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [oauthStatus, setOauthStatus] = useState(null);
  const [connecting, setConnecting] = useState(false);

  const transport = data.transport || 'stdio';

  useEffect(() => {
    if (transport !== 'http' || !slug) return;
    let active = true;
    fetch(`${API_BASE}/api/settings/mcp-servers/oauth-status`, {
      credentials: 'include',
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((all) => {
        if (active && all && typeof all === 'object') {
          setOauthStatus(all[slug] || null);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [slug, transport]);

  const startOAuth = async () => {
    setConnecting(true);
    try {
      const res = await fetch(
        `${API_BASE}/api/settings/mcp-servers/${slug}/oauth/start`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({}),
        },
      );
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
      if (body.authorization_url) {
        window.open(body.authorization_url, '_blank');
      }
    } catch (err) {
      setTestResult({ ok: false, error: err.message });
    } finally {
      setConnecting(false);
    }
  };

  const disconnectOAuth = async () => {
    try {
      await fetch(`${API_BASE}/api/settings/mcp-servers/${slug}/oauth`, {
        method: 'DELETE',
        credentials: 'include',
      });
      setOauthStatus({ connected: false });
      setTestResult(null);
    } catch (err) {
      setTestResult({ ok: false, error: err.message });
    }
  };

  const runTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await fetch(`${API_BASE}/api/settings/mcp-servers/${slug}/test`, {
        method: 'POST',
        credentials: 'include',
      });
      const body = await res.json();
      setTestResult(body);
    } catch (err) {
      setTestResult({ ok: false, error: err.message });
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="space-y-4">
      <SectionCard
        title="MCP Server Configuration"
        description="Save your changes before clicking Connect or Test Connection to verify discovered tools."
      >
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <ToggleSwitch
            checked={data.enabled !== false}
            onChange={(v) => onChange({ ...data, enabled: v })}
            label={data.enabled !== false ? 'Enabled in agent harness' : 'Disabled'}
          />
          <div className="flex items-center gap-2">
            {transport === 'http' && (
              oauthStatus?.connected ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={disconnectOAuth}
                >
                  <Unlink className="h-3.5 w-3.5 mr-1.5" />
                  Disconnect OAuth
                </Button>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={startOAuth}
                  disabled={connecting}
                >
                  <KeyRound className="h-3.5 w-3.5 mr-1.5" />
                  {connecting ? 'Starting…' : 'Connect OAuth'}
                </Button>
              )
            )}
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={runTest}
              disabled={testing}
            >
              {testing ? (
                <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />
              ) : (
                <Plug className="h-3.5 w-3.5 mr-1.5" />
              )}
              Test Connection
            </Button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Name</span>
            <input
              value={data.name || ''}
              onChange={(e) => onChange({ ...data, name: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="text-muted-foreground">Transport</span>
            <select
              value={transport}
              onChange={(e) => {
                const next = e.target.value;
                const patched = { ...data, transport: next };
                if (next === 'stdio' && !patched.command) patched.command = 'uvx';
                if (next === 'http' && !patched.url) patched.url = 'http://localhost:8080/mcp';
                onChange(patched);
              }}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            >
              <option value="stdio">stdio</option>
              <option value="http">http</option>
              <option value="in-process">in-process</option>
            </select>
          </label>
        </div>

        <label className="block space-y-1 text-xs">
          <span className="text-muted-foreground">Description</span>
          <input
            value={data.description || ''}
            onChange={(e) => onChange({ ...data, description: e.target.value })}
            className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs"
          />
        </label>

        {transport === 'stdio' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Command</span>
              <input
                value={data.command || ''}
                onChange={(e) => onChange({ ...data, command: e.target.value })}
                className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
            </label>
            <label className="space-y-1 text-xs">
              <span className="text-muted-foreground">Args (space-separated)</span>
              <input
                value={Array.isArray(data.args) ? data.args.join(' ') : ''}
                onChange={(e) =>
                  onChange({
                    ...data,
                    args: e.target.value
                      .split(/\s+/)
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
              />
            </label>
          </div>
        )}

        {transport === 'http' && (
          <label className="block space-y-1 text-xs">
            <span className="text-muted-foreground">Endpoint URL</span>
            <input
              value={data.url || ''}
              onChange={(e) => onChange({ ...data, url: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
        )}

        {transport === 'in-process' && (
          <label className="block space-y-1 text-xs">
            <span className="text-muted-foreground">Python Module</span>
            <input
              value={data.module || ''}
              onChange={(e) => onChange({ ...data, module: e.target.value })}
              className="w-full px-2.5 py-1.5 rounded-md border border-border bg-background text-xs font-mono"
            />
          </label>
        )}

        {testResult && (
          <div
            className={`rounded-lg border p-3 text-xs space-y-1.5 ${
              testResult.ok
                ? 'border-emerald-500/30 bg-emerald-500/5'
                : 'border-destructive/30 bg-destructive/5'
            }`}
          >
            <div className="flex items-center gap-1.5 font-medium">
              {testResult.ok ? (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                  <span>Connected — {testResult.tool_count} tool(s) discovered</span>
                </>
              ) : (
                <>
                  <XCircle className="h-3.5 w-3.5 text-destructive" />
                  <span>Connection failed: {testResult.error}</span>
                </>
              )}
            </div>
            {testResult.tools?.length > 0 && (
              <div className="font-mono text-[11px] text-muted-foreground space-y-0.5 max-h-40 overflow-y-auto">
                {testResult.tools.map((t) => (
                  <div key={t.name}>{t.name}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

export default function VisualConfigEditor({ kind, slug, draft, setDraft }) {
  let parsed = null;
  let parseError = null;
  try {
    parsed = JSON.parse(draft || '{}');
  } catch (err) {
    parseError = err.message;
  }

  if (parseError || !parsed || typeof parsed !== 'object') {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-4 text-xs text-destructive">
          Unable to render visual editor because the raw JSON currently has a
          syntax error: <span className="font-mono">{parseError}</span>. Switch
          to the Raw tab to fix the JSON syntax.
        </div>
      </div>
    );
  }

  const update = (nextObj) => {
    setDraft(JSON.stringify(nextObj, null, 2) + '\n');
  };

  let body = null;
  if (kind === 'mcp-servers') {
    body = <McpServerVisualEditor slug={slug} data={parsed} onChange={update} />;
  } else if (kind === 'config') {
    switch (slug) {
      case 'models':
        body = <ModelsVisualEditor data={parsed} onChange={update} />;
        break;
      case 'api-configs':
        body = <ApiConfigsVisualEditor data={parsed} onChange={update} />;
        break;
      case 'financial-data':
        body = <FinancialDataVisualEditor data={parsed} onChange={update} />;
        break;
      case 'permissions':
        body = <PermissionsVisualEditor data={parsed} onChange={update} />;
        break;
      case 'hooks':
        body = <HooksVisualEditor data={parsed} onChange={update} />;
        break;
      case 'news-feeds':
        body = <NewsFeedsVisualEditor data={parsed} onChange={update} />;
        break;
      case 'market-internals':
        body = <MarketInternalsVisualEditor data={parsed} onChange={update} />;
        break;
      default:
        body = null;
    }
  }

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="max-w-4xl mx-auto">{body}</div>
    </div>
  );
}

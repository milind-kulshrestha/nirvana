import { useState, useEffect } from 'react';
import { BarChart3, ChevronDown, ChevronRight, AlertTriangle } from 'lucide-react';
import { API_BASE } from '../../config';
import { formatCost } from './formatCost';

/**
 * 30-day usage insights — token/cost/tool-usage analytics from the turn logs.
 *
 * A section inside the Log Inspector (not a new page). Cost is the sum of the
 * logged `cost` field from the backend; null-cost calls are surfaced as "cost
 * unknown", never counted as zero. Per-model pricing comes from LiteLLM's cost
 * map on the backend — a model LiteLLM does not know is flagged, never guessed.
 */
export default function UsageInsights() {
  const [report, setReport] = useState(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE}/api/logs/insights?days=30`, { credentials: 'include' })
      .then((res) => {
        if (!res.ok) throw new Error('Failed to fetch usage insights');
        return res.json();
      })
      .then((data) => {
        if (!cancelled) setReport(data);
      })
      .catch((err) => console.error('Usage insights error:', err));
    return () => {
      cancelled = true;
    };
  }, []);

  if (!report) return null;

  const totalTokens =
    (report.total_input_tokens || 0) + (report.total_output_tokens || 0);
  const models = Object.entries(report.by_model || {}).sort(
    (a, b) => (b[1].cost || 0) - (a[1].cost || 0),
  );
  const tools = Object.entries(report.by_tool || {}).sort((a, b) => b[1] - a[1]);

  return (
    <div className="border-b border-border/80">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-2 px-3.5 py-2.5 text-left hover:bg-accent/55 transition-colors duration-fast"
      >
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
        )}
        <BarChart3 className="h-3.5 w-3.5 text-primary shrink-0" />
        <span className="text-xs font-semibold text-foreground">
          Last {report.days}d
        </span>
        <span className="ml-auto font-mono tabular-nums text-[10.5px] text-muted-foreground">
          {formatCost(report.total_cost, 2)} · {totalTokens.toLocaleString()} tok
        </span>
      </button>

      {open && (
        <div className="px-3 pb-3 space-y-3">
          {/* Totals */}
          <div className="grid grid-cols-2 gap-2">
            <Stat label="Total cost" value={formatCost(report.total_cost, 2)} />
            <Stat label="Total tokens" value={totalTokens.toLocaleString()} />
            <Stat
              label="Input tokens"
              value={(report.total_input_tokens || 0).toLocaleString()}
            />
            <Stat
              label="Output tokens"
              value={(report.total_output_tokens || 0).toLocaleString()}
            />
          </div>

          {report.unknown_cost_calls > 0 && (
            <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
              <AlertTriangle className="h-3 w-3 text-primary shrink-0" />
              {report.unknown_cost_calls} call
              {report.unknown_cost_calls === 1 ? '' : 's'} with cost unknown
              (not counted)
            </div>
          )}

          {/* Per-model breakdown */}
          {models.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground/70 mb-1.5">
                By model
              </div>
              <div className="space-y-1.5">
                {models.map(([name, m]) => (
                  <div key={name} className="text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-foreground truncate">
                        {name}
                      </span>
                      <span className="text-muted-foreground shrink-0">
                        {formatCost(m.cost, 3)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 text-[10px] text-muted-foreground/70">
                      <span>
                        {(
                          (m.input_tokens || 0) + (m.output_tokens || 0)
                        ).toLocaleString()}{' '}
                        tok
                      </span>
                      <span>· {m.calls} calls</span>
                      {m.pricing_known ? (
                        <span>
                          · ${(m.input_cost_per_token * 1e6).toFixed(2)}/$
                          {(m.output_cost_per_token * 1e6).toFixed(2)} per Mtok
                        </span>
                      ) : (
                        <span className="text-primary">· pricing unknown</span>
                      )}
                      {m.unknown_cost_calls > 0 && (
                        <span className="text-primary">
                          · {m.unknown_cost_calls} cost unknown
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Per-tool call counts */}
          {tools.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground/70 mb-1.5">
                By tool
              </div>
              <div className="space-y-1">
                {tools.map(([name, count]) => (
                  <div
                    key={name}
                    className="flex items-center justify-between text-xs"
                  >
                    <span className="font-mono text-foreground truncate">
                      {name}
                    </span>
                    <span className="text-muted-foreground shrink-0">
                      {count.toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="surface-card rounded-lg px-2.5 py-2">
      <div className="text-[10px] uppercase tracking-[0.06em] text-muted-foreground">{label}</div>
      <div className="text-[13px] font-mono font-semibold text-foreground tabular-nums mt-0.5">
        {value}
      </div>
    </div>
  );
}

import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, RefreshCw } from 'lucide-react';

export default function VerifierDisclosureBlock({ block, disclosure: disclosureProp, onVerify }) {
  const [expanded, setExpanded] = useState(false);
  const data = disclosureProp || block?.content || {};
  const {
    checks_failed = [],
    disclosure = '',
    repaired = false,
    total_claims = 0,
    unverified = [],
    stale = [],
  } = data;

  const uniqueChecks = [...new Set(checks_failed)];

  if (repaired) {
    return (
      <div className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-success/30 bg-success/10 px-2.5 py-1 text-xs text-success">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
        <span>Figures re-fetched and verified</span>
      </div>
    );
  }

  const unverifiedCount = unverified.length;
  const staleCount = stale.length;
  const hasStructuredItems = unverifiedCount > 0 || staleCount > 0;

  let summaryText = 'Some figures could not be verified against tool results';
  if (unverifiedCount > 0 && staleCount > 0) {
    summaryText = `${unverifiedCount} not from tool results · ${staleCount} stale`;
  } else if (unverifiedCount > 0) {
    const ofTotal = total_claims > unverifiedCount ? ` of ${total_claims}` : '';
    const noun = unverifiedCount === 1 ? 'figure' : 'figures';
    summaryText = `${unverifiedCount}${ofTotal} ${noun} not from tool results`;
  } else if (staleCount > 0) {
    const noun = staleCount === 1 ? 'figure' : 'figures';
    summaryText = `${staleCount} ${noun} may be stale`;
  }

  return (
    <div className="mt-3 rounded-lg border border-warning/30 bg-warning/5 text-xs">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-foreground/90 hover:bg-warning/10 transition-colors rounded-lg"
      >
        <span className="flex items-center gap-2 min-w-0">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warning" />
          <span className="font-medium truncate">{summaryText}</span>
          {unverifiedCount > 0 && (
            <span className="hidden sm:inline text-muted-foreground">
              — tagged inline with <span className="font-mono text-warning">?</span>
            </span>
          )}
        </span>
        <span className="flex items-center gap-1 shrink-0 text-muted-foreground">
          <span>{expanded ? 'Hide' : 'Details'}</span>
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </span>
      </button>

      {expanded && (
        <div className="border-t border-warning/20 px-3 py-2.5 space-y-2.5">
          {unverifiedCount > 0 && (
            <div>
              <p className="text-[11px] text-muted-foreground mb-1.5">
                Not found in session tool outputs (may be model estimates or recall):
              </p>
              <div className="flex flex-wrap gap-1.5">
                {unverified.map((item) => (
                  <span
                    key={item.raw}
                    className="inline-flex items-center rounded bg-warning/15 px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                  >
                    {item.raw}
                  </span>
                ))}
              </div>
            </div>
          )}

          {staleCount > 0 && (
            <div>
              <p className="text-[11px] text-muted-foreground mb-1.5">
                Past freshness TTL:
              </p>
              <div className="flex flex-wrap gap-1.5">
                {stale.map((item) => (
                  <span
                    key={item.raw}
                    title={item.as_of ? `as of ${item.as_of}` : undefined}
                    className="inline-flex items-center gap-1 rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                  >
                    {item.raw}
                    {item.as_of && (
                      <span className="text-[10px] text-muted-foreground">
                        ({item.as_of.slice(0, 16).replace('T', ' ')})
                      </span>
                    )}
                  </span>
                ))}
              </div>
            </div>
          )}

          {!hasStructuredItems && disclosure && (
            <p className="text-foreground/80">{disclosure}</p>
          )}

          {uniqueChecks.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex flex-wrap gap-1.5">
                {uniqueChecks.map((check) => (
                  <span
                    key={check}
                    className="inline-flex items-center rounded-full bg-warning/15 px-2 py-0.5 text-[10px] font-medium text-warning"
                  >
                    {check}
                  </span>
                ))}
              </div>
              {onVerify && unverifiedCount > 0 && (
                <button
                  type="button"
                  onClick={() => onVerify(unverified)}
                  className="inline-flex items-center gap-1 rounded-md border border-warning/40 bg-background/80 px-2 py-1 text-[11px] font-medium text-foreground hover:bg-warning/10 transition-colors"
                >
                  <RefreshCw className="h-3 w-3" />
                  Verify these figures
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

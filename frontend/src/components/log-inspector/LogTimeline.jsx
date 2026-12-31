import { useState } from 'react';
import {
  MessageSquare,
  Cpu,
  Wrench,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  DollarSign,
  Clock,
  Zap,
  Hash,
  XCircle,
} from 'lucide-react';
import useLogStore from '../../stores/logStore';
import { formatCost } from './formatCost';
import { computeLogSummary } from './logSummary';

function formatTokens(n) {
  if (n == null) return '—';
  if (!n) return '0';
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

function formatMs(ms) {
  if (!ms) return '—';
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatTime(ts) {
  if (!ts) return '';
  try {
    return new Date(ts).toLocaleTimeString();
  } catch {
    return '';
  }
}

function Chip({ children, className = '' }) {
  return (
    <span
      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-medium ${className}`}
    >
      {children}
    </span>
  );
}

function ExpandableSection({ label, children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="mt-1.5">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1 text-[10px] text-primary/80 hover:text-primary transition-colors"
      >
        {open ? (
          <ChevronDown className="h-2.5 w-2.5" />
        ) : (
          <ChevronRight className="h-2.5 w-2.5" />
        )}
        {label}
      </button>
      {open && (
        <pre className="mt-1 p-2 bg-muted/50 rounded-md text-[10px] text-foreground/80 overflow-x-auto max-h-60 overflow-y-auto font-mono whitespace-pre-wrap break-all">
          {children}
        </pre>
      )}
    </div>
  );
}

// ── Event renderers ─────────────────────────────────────────────

function TurnStartEvent({ event }) {
  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-foreground">Turn started</span>
        {event.model && (
          <Chip className="bg-blue-500/10 text-blue-400">{event.model.split('/').pop()}</Chip>
        )}
        {event.agent_slug && (
          <Chip className="bg-purple-500/10 text-purple-400">{event.agent_slug}</Chip>
        )}
      </div>
      {event.query && (
        <p className="text-[11px] text-muted-foreground mt-1 line-clamp-2">{event.query}</p>
      )}
      {event.system_prompt_hash && (
        <p className="text-[10px] text-muted-foreground/50 mt-0.5 font-mono">
          prompt: {event.system_prompt_hash}
        </p>
      )}
    </div>
  );
}

function LlmCallEvent({ event, detailed }) {
  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-foreground">LLM call</span>
        <Chip className="bg-muted text-muted-foreground">iter {event.iter}</Chip>
        <Chip className="bg-blue-500/10 text-blue-400">
          <Hash className="h-2 w-2" />
          {formatTokens(event.in_tok)} in / {formatTokens(event.out_tok)} out
        </Chip>
        {event.cost != null && (
          <Chip className="bg-emerald-500/10 text-emerald-400">
            <DollarSign className="h-2 w-2" />
            {formatCost(event.cost)}
          </Chip>
        )}
        <Chip className="bg-muted text-muted-foreground">
          <Clock className="h-2 w-2" />
          {formatMs(event.dur_ms)}
        </Chip>
        {event.status === 'interrupted' && (
          <Chip className="bg-red-500/10 text-red-400">interrupted</Chip>
        )}
        {event.finish && (
          <Chip className={`${event.finish === 'stop' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}`}>
            {event.finish}
          </Chip>
        )}
      </div>
      {detailed && event.response_text && (
        <ExpandableSection label="Response text">
          {event.response_text}
        </ExpandableSection>
      )}
    </div>
  );
}

function ToolCallEvent({ event, detailed }) {
  const inputStr =
    typeof event.input === 'string'
      ? event.input
      : JSON.stringify(event.input, null, 2);

  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-foreground font-mono">{event.tool}</span>
        {event.ok ? (
          <Chip className="bg-emerald-500/10 text-emerald-400">
            <CheckCircle2 className="h-2 w-2" />
            ok
          </Chip>
        ) : (
          <Chip className="bg-red-500/10 text-red-400">
            <XCircle className="h-2 w-2" />
            error
          </Chip>
        )}
        <Chip className="bg-muted text-muted-foreground">
          <Clock className="h-2 w-2" />
          {formatMs(event.dur_ms)}
        </Chip>
        {event.perm && (
          <Chip className={`${event.perm === 'allow' ? 'bg-emerald-500/10 text-emerald-400' : event.perm === 'ask' ? 'bg-amber-500/10 text-amber-400' : 'bg-red-500/10 text-red-400'}`}>
            {event.perm}{event.perm_source ? ` · ${event.perm_source}` : ''}
          </Chip>
        )}
      </div>
      {inputStr && inputStr !== '{}' && (
        <ExpandableSection label="Input">
          {inputStr}
        </ExpandableSection>
      )}
      {detailed && event.output_full ? (
        <ExpandableSection label="Output (full)">
          {event.output_full}
        </ExpandableSection>
      ) : event.output_preview ? (
        <ExpandableSection label="Output (preview)">
          {event.output_preview}
        </ExpandableSection>
      ) : null}
      {event.error && (
        <p className="text-[10px] text-red-400 mt-1">{event.error}</p>
      )}
    </div>
  );
}

function ContextEventItem({ event }) {
  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-foreground">{event.kind}</span>
        {event.outcome && (
          <Chip className={`${event.outcome === 'success' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}`}>
            {event.outcome}
          </Chip>
        )}
        {event.failure_class && (
          <Chip className="bg-red-500/10 text-red-400">{event.failure_class}</Chip>
        )}
        {event.error_type && (
          <Chip className="bg-red-500/10 text-red-400 font-mono">{event.error_type}</Chip>
        )}
        {event.status_code != null && (
          <Chip className="bg-red-500/10 text-red-400">HTTP {event.status_code}</Chip>
        )}
        {event.phase && (
          <Chip className="bg-muted text-muted-foreground">phase: {event.phase}</Chip>
        )}
        {Array.isArray(event.in_flight) && event.in_flight.length > 0 && (
          <Chip className="bg-amber-500/10 text-amber-400 font-mono">
            in-flight: {event.in_flight.join(', ')}
          </Chip>
        )}
        {event.tier != null && <Chip className="bg-muted text-muted-foreground">tier {event.tier}</Chip>}
        {event.cleared != null && (
          <Chip className="bg-red-500/10 text-red-400">cleared {event.cleared}</Chip>
        )}
        {event.kept != null && (
          <Chip className="bg-emerald-500/10 text-emerald-400">kept {event.kept}</Chip>
        )}
        {event.retry != null && (
          <Chip className="bg-amber-500/10 text-amber-400">retry #{event.retry}</Chip>
        )}
        {event.attempt != null && (
          <Chip className="bg-muted text-muted-foreground">attempt #{event.attempt}</Chip>
        )}
        {event.iteration != null && (
          <Chip className="bg-muted text-muted-foreground">iter {event.iteration}</Chip>
        )}
      </div>
    </div>
  );
}

function VerifyAnalysisEvent({ event }) {
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <span className="text-xs font-medium text-foreground">Numeric verification</span>
      <Chip className={event.passed ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}>
        {event.passed ? 'passed' : 'flagged'}
      </Chip>
      {event.repaired && (
        <Chip className="bg-blue-500/10 text-blue-400">repaired</Chip>
      )}
      {Array.isArray(event.failed_checks) && event.failed_checks.length > 0 && (
        <Chip className="bg-amber-500/10 text-amber-400 font-mono">
          {event.failed_checks.join(', ')}
        </Chip>
      )}
    </div>
  );
}

function MemoryExtractionEvent({ event }) {
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <span className="text-xs font-medium text-foreground">
        Memory extraction ({event.kind || 'memory'})
      </span>
      {event.outcome && (
        <Chip className={event.outcome === 'success' || event.outcome === 'no-facts' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}>
          {event.outcome}
        </Chip>
      )}
      {(event.in_tok != null || event.out_tok != null) && (
        <Chip className="bg-blue-500/10 text-blue-400">
          {formatTokens(event.in_tok)} in / {formatTokens(event.out_tok)} out
        </Chip>
      )}
      {event.cost != null && (
        <Chip className="bg-emerald-500/10 text-emerald-400">
          {formatCost(event.cost)}
        </Chip>
      )}
      {event.dur_ms != null && (
        <Chip className="bg-muted text-muted-foreground">{formatMs(event.dur_ms)}</Chip>
      )}
      {event.reason && (
        <Chip className="bg-muted text-muted-foreground">{event.reason}</Chip>
      )}
    </div>
  );
}

function TurnEndEvent({ event }) {
  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-foreground">Turn complete</span>
        <Chip className="bg-muted text-muted-foreground">{event.iters} iter{event.iters !== 1 ? 's' : ''}</Chip>
        <Chip className="bg-blue-500/10 text-blue-400">
          <Hash className="h-2 w-2" />
          {formatTokens(event.in_tok)} in / {formatTokens(event.out_tok)} out
        </Chip>
        {event.cost != null && (
          <Chip className="bg-emerald-500/10 text-emerald-400">
            <DollarSign className="h-2 w-2" />
            {formatCost(event.cost)}
          </Chip>
        )}
        <Chip className="bg-muted text-muted-foreground">
          <Clock className="h-2 w-2" />
          {formatMs(event.dur_ms)}
        </Chip>
        {event.tools > 0 && (
          <Chip className="bg-amber-500/10 text-amber-400">
            <Wrench className="h-2 w-2" />
            {event.tools} tool{event.tools !== 1 ? 's' : ''}
          </Chip>
        )}
      </div>
    </div>
  );
}

// ── Dot color + icon by event type ─────────────────────────────

const EVENT_CONFIG = {
  turn_start: { color: 'bg-emerald-400', Icon: MessageSquare },
  llm_call: { color: 'bg-blue-400', Icon: Cpu },
  tool_call: { color: 'bg-amber-400', Icon: Wrench },
  context_event: { color: 'bg-red-400', Icon: AlertTriangle },
  turn_end: { color: 'bg-muted-foreground/40', Icon: CheckCircle2 },
};

// ── Main component ──────────────────────────────────────────────

export default function LogTimeline() {
  const events = useLogStore((s) => s.events);
  const loading = useLogStore((s) => s.eventsLoading);
  const selectedId = useLogStore((s) => s.selectedConversationId);
  const title = useLogStore((s) => s.conversationTitle);
  const detailed = useLogStore((s) => s.detailedView);

  if (!selectedId) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-muted-foreground/40">
        <Cpu className="h-8 w-8 mb-3" />
        <p className="text-sm">Select a conversation to inspect</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-40 text-muted-foreground/50">
        <Clock className="h-4 w-4 animate-spin mr-2" />
        <span className="text-xs">Loading events...</span>
      </div>
    );
  }

  // Cost totals from every llm_call so interrupted turns count and the
  // timeline matches the conversation list (#233); see computeLogSummary.
  const summary = computeLogSummary(events);

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="px-4 pb-3 border-b border-border shrink-0">
        <h2 className="text-sm font-semibold text-foreground truncate">
          {title || `Conversation ${selectedId}`}
        </h2>

        {/* Summary bar */}
        <div className="flex items-center gap-4 mt-2 text-[10px] text-muted-foreground">
          <span className="flex items-center gap-1">
            <Zap className="h-2.5 w-2.5" />
            {summary.turns} turn{summary.turns !== 1 ? 's' : ''}
          </span>
          <span className="flex items-center gap-1">
            <Hash className="h-2.5 w-2.5" />
            {summary.totalTokens.toLocaleString()} tokens
          </span>
          <span className="flex items-center gap-1">
            <DollarSign className="h-2.5 w-2.5" />
            {formatCost(summary.totalCost)}
          </span>
          <span className="flex items-center gap-1">
            <Wrench className="h-2.5 w-2.5" />
            {summary.totalTools} tools
          </span>
          <span className="flex items-center gap-1">
            <Clock className="h-2.5 w-2.5" />
            {formatMs(summary.totalDuration)}
          </span>
        </div>
      </div>

      {/* Timeline */}
      <div className="flex-1 overflow-y-auto px-4 py-3">
        {events.length === 0 && (
          <div className="flex flex-col items-center justify-center h-32 text-muted-foreground/40">
            <p className="text-xs">No events recorded</p>
          </div>
        )}

        <div className="space-y-0">
          {events.map((event, i) => {
            const config = EVENT_CONFIG[event.event] || EVENT_CONFIG.context_event;
            const EventIcon = config.Icon;
            const isLast = i === events.length - 1;

            let content = null;
            switch (event.event) {
              case 'turn_start':
                content = <TurnStartEvent event={event} />;
                break;
              case 'llm_call':
                content = <LlmCallEvent event={event} detailed={detailed} />;
                break;
              case 'tool_call':
                content = <ToolCallEvent event={event} detailed={detailed} />;
                break;
              case 'context_event':
                content = <ContextEventItem event={event} />;
                break;
              case 'verify_analysis':
                content = <VerifyAnalysisEvent event={event} />;
                break;
              case 'memory_extraction':
                content = <MemoryExtractionEvent event={event} />;
                break;
              case 'turn_end':
                content = <TurnEndEvent event={event} />;
                break;
              default:
                content = (
                  <pre className="text-[10px] text-muted-foreground font-mono">
                    {JSON.stringify(event, null, 2)}
                  </pre>
                );
            }

            return (
              <div key={i} className="flex gap-3">
                {/* Timeline column */}
                <div className="flex flex-col items-center shrink-0 pt-1">
                  <div
                    className={`w-2.5 h-2.5 rounded-full ${config.color} ring-2 ring-background shrink-0`}
                  />
                  {!isLast && <div className="w-px flex-1 bg-border mt-1" />}
                </div>

                {/* Content */}
                <div className="pb-4 min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <EventIcon className="h-3 w-3 text-muted-foreground/50 shrink-0" />
                    <span className="text-[10px] text-muted-foreground/50">
                      {formatTime(event.ts)}
                    </span>
                  </div>
                  {content}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

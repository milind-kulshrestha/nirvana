import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import useChatStore from '../../../stores/chatStore';
import AttachmentChip from '../AttachmentChip';
import ToolResultArtifact from './artifacts/ToolResultArtifact';
import ExecArtifacts from './artifacts/ExecArtifacts';
import MutationResult from './MutationResult';
import VerifierDisclosureBlock from './VerifierDisclosureBlock';
import { buildProvenanceMarkdownComponents } from './annotateUnverifiedFigures';
import { isMutationTool } from './mutationTools';

function toolChipLabel(tc) {
  if (tc.status === 'streaming') {
    return `Writing ${tc.tool}…${tc.lines ? ` ${tc.lines} lines` : ''}`;
  }
  if (tc.status === 'running' && tc.activity_text) return tc.activity_text;
  return tc.tool;
}

function subagentLabel(sa) {
  switch (sa.status) {
    case 'started':
      return 'starting';
    case 'thinking':
      return sa.steps ? `thinking · ${sa.steps} tool calls` : 'thinking';
    case 'tool':
      return `used ${sa.tool}${sa.ok === false ? ' (failed)' : ''}`;
    case 'timed_out':
      return 'timed out';
    case 'failed':
      return 'failed';
    default:
      return `done · ${sa.steps} tool calls`;
  }
}

function subagentDot(sa) {
  if (sa.status === 'done') return 'bg-success';
  if (sa.status === 'timed_out' || sa.status === 'failed') return 'bg-destructive';
  return 'bg-warning animate-pulse';
}

export default function MessageBlock({ block }) {
  const { isStreaming, messages, sendMessage } = useChatStore();
  const content = block.content;
  const { text, toolCalls, thinking, notices, status, reason, action } = content || {};
  const verifierDisclosure = content?.verifierDisclosure;
  const componentContext = block.metadata?.componentContext || null;

  const markdownComponents = useMemo(
    () => buildProvenanceMarkdownComponents(verifierDisclosure),
    [verifierDisclosure]
  );

  const handleVerifyFigures = (unverifiedItems) => {
    if (isStreaming || !unverifiedItems?.length) return;
    const sample = unverifiedItems.slice(0, 12).map((u) => u.raw).join(', ');
    const extra = unverifiedItems.length > 12 ? ` (+${unverifiedItems.length - 12} more)` : '';
    sendMessage(`Please verify these figures using market data tools or Python: ${sample}${extra}`);
  };

  // Check if this is the last assistant block currently streaming
  const isLastAssistant =
    block.role === 'assistant' &&
    isStreaming &&
    block.sourceMessageId === messages[messages.length - 1]?.id;

  return (
    <div>
      {/* Turn stopped early — keep what was shown, say so (#326) */}
      {status === 'incomplete' && (
        <div
          role="status"
          className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-foreground"
        >
          {text || toolCalls?.length
            ? <>Stopped — {reason || 'the turn did not finish'}. What's below is a partial result.</>
            : <>Couldn't answer — {reason || 'the turn did not finish'}</>}
          {action === 'settings' && (
            <>
              {' '}
              <Link to="/settings/api-keys" className="font-medium text-primary underline-offset-2 hover:underline">
                Open Settings → API Keys
              </Link>
            </>
          )}
        </div>
      )}

      {/* Tool shortfalls the user must know about, e.g. a missing API key (#312) */}
      {notices && notices.length > 0 && (
        <div className="mb-3 space-y-1.5">
          {notices.map((n) => (
            <div
              key={`${n.kind}-${n.tool}`}
              role="alert"
              className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs text-foreground"
            >
              <span className="font-mono font-medium">{n.tool}</span> is unavailable — {n.message}{' '}
              <Link to="/settings/api-keys" className="font-medium text-primary underline-offset-2 hover:underline">
                Settings → API Keys
              </Link>
            </div>
          ))}
        </div>
      )}

      {/* Thinking trace — native <details>, open while the turn is live (#310) */}
      {thinking && (
        <details open={isLastAssistant || undefined} className="mb-3 group">
          <summary className="cursor-pointer select-none text-[11px] font-medium text-muted-foreground hover:text-foreground">
            Thinking
          </summary>
          <div className="mt-1.5 whitespace-pre-wrap border-l-2 border-border pl-3 text-xs leading-relaxed text-muted-foreground">
            {thinking}
          </div>
        </details>
      )}

      {/* Tool calls */}
      {toolCalls && toolCalls.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {toolCalls.map((tc, j) => (
            <span
              key={tc.tool_use_id || j}
              title={tc.activity_text || undefined}
              className="inline-flex items-center gap-1.5 text-[11px] font-mono px-2 py-0.5 rounded-md bg-muted/80 text-muted-foreground"
            >
              {tc.status === 'done' ? (
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-success" />
              ) : (
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-warning animate-pulse" />
              )}
              {toolChipLabel(tc)}
            </span>
          ))}
        </div>
      )}

      {/* Delegated subagents — one live row per child (#322) */}
      {toolCalls &&
        toolCalls
          .filter((tc) => tc.subagents && tc.subagents.length > 0)
          .map((tc, j) => (
            <details key={`subagents-${tc.tool_use_id || j}`} open className="mb-3">
              <summary className="cursor-pointer select-none text-[11px] font-medium text-muted-foreground hover:text-foreground">
                Subagents ({tc.subagents.length})
              </summary>
              <ul className="mt-1.5 space-y-1 border-l-2 border-border pl-3">
                {tc.subagents.map((sa, k) => (
                  <li key={k} className="flex items-center gap-2 text-xs text-muted-foreground">
                    <span className={`inline-block w-1.5 h-1.5 shrink-0 rounded-full ${subagentDot(sa)}`} />
                    <span className="truncate text-foreground">{sa.goal}</span>
                    <span className="shrink-0">· {subagentLabel(sa)}</span>
                  </li>
                ))}
              </ul>
            </details>
          ))}

      {toolCalls && toolCalls.some((tc) => isMutationTool(tc.tool) && tc.status === 'done' && tc.output != null) && (
        <div className="mb-3 space-y-2">
          {toolCalls
            .filter((tc) => isMutationTool(tc.tool) && tc.status === 'done' && tc.output != null)
            .map((tc, j) => <MutationResult key={`mutation-${j}`} toolCall={tc} />)}
        </div>
      )}

      {/* Typed tool-result artifacts (table / chart / quote-card) */}
      {toolCalls && toolCalls.some((tc) => tc.render_hint && tc.status === 'done' && tc.output != null) && (
        <div className="mb-3 space-y-2">
          {toolCalls
            .filter((tc) => tc.render_hint && tc.status === 'done' && tc.output != null)
            .map((tc, j) => (
              <ToolResultArtifact key={`art-${j}`} toolCall={tc} />
            ))}
        </div>
      )}

      {/* execute_python artifacts (chart / table / report files) */}
      {toolCalls &&
        toolCalls
          .filter((tc) => tc.tool === 'execute_python' && tc.status === 'done' && tc.output != null)
          .map((tc, j) => <ExecArtifacts key={`exec-${j}`} toolCall={tc} />)}

      {/* Content */}
      <div className="text-sm text-foreground leading-relaxed">
        <div className="prose prose-sm max-w-none dark:prose-invert prose-headings:text-foreground prose-p:text-foreground prose-strong:text-foreground prose-code:text-primary prose-code:bg-muted/60 prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-xs">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
            {text || ''}
          </ReactMarkdown>
        </div>

        {verifierDisclosure && block.role === 'assistant' && !isLastAssistant && (
          <VerifierDisclosureBlock
            disclosure={verifierDisclosure}
            onVerify={!isStreaming ? handleVerifyFigures : undefined}
          />
        )}

        {isLastAssistant && (
          <span className="mt-2 inline-block w-2 h-4 bg-primary/60 animate-pulse rounded-sm" />
        )}

        {componentContext && block.role === 'user' && (
          <div className="mt-3">
            <AttachmentChip context={componentContext} />
          </div>
        )}
      </div>
    </div>
  );
}

import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import useChatStore from '../../../stores/chatStore';
import AttachmentChip from '../AttachmentChip';
import ToolResultArtifact from './artifacts/ToolResultArtifact';
import ExecArtifacts from './artifacts/ExecArtifacts';
import MutationResult from './MutationResult';
import { isMutationTool } from './mutationTools';

export default function MessageBlock({ block }) {
  const { isStreaming, messages } = useChatStore();
  const { text, toolCalls } = block.content || {};
  const componentContext = block.metadata?.componentContext || null;

  // Check if this is the last assistant block currently streaming
  const isLastAssistant =
    block.role === 'assistant' &&
    isStreaming &&
    block.sourceMessageId === messages[messages.length - 1]?.id;

  return (
    <div>
      {/* Tool calls */}
      {toolCalls && toolCalls.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {toolCalls.map((tc, j) => (
            <span
              key={j}
              className="inline-flex items-center gap-1.5 text-[11px] font-mono px-2 py-0.5 rounded-md bg-muted/80 text-muted-foreground"
            >
              {tc.status === 'running' ? (
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-warning animate-pulse" />
              ) : (
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-success" />
              )}
              {tc.tool}
            </span>
          ))}
        </div>
      )}

      {toolCalls && toolCalls.some((tc) => isMutationTool(tc.tool) && tc.status === 'done') && (
        <div className="mb-3 space-y-2">
          {toolCalls
            .filter((tc) => isMutationTool(tc.tool) && tc.status === 'done')
            .map((tc, j) => <MutationResult key={`mutation-${j}`} toolCall={tc} />)}
        </div>
      )}

      {/* Typed tool-result artifacts (table / chart / quote-card) */}
      {toolCalls && toolCalls.some((tc) => tc.render_hint && tc.status === 'done') && (
        <div className="mb-3 space-y-2">
          {toolCalls
            .filter((tc) => tc.render_hint && tc.status === 'done')
            .map((tc, j) => (
              <ToolResultArtifact key={`art-${j}`} toolCall={tc} />
            ))}
        </div>
      )}

      {/* execute_python artifacts (chart / table / report files) */}
      {toolCalls &&
        toolCalls
          .filter((tc) => tc.tool === 'execute_python' && tc.status === 'done')
          .map((tc, j) => <ExecArtifacts key={`exec-${j}`} toolCall={tc} />)}

      {/* Content */}
      <div className="text-sm text-foreground leading-relaxed">
        <div className="prose prose-sm max-w-none dark:prose-invert prose-headings:text-foreground prose-p:text-foreground prose-strong:text-foreground prose-code:text-primary prose-code:bg-muted/60 prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-xs">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{text || ''}</ReactMarkdown>
        </div>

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

import { useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import useChatStore from '../../stores/chatStore';
import AttachmentChip from '../canvas/AttachmentChip';
import ToolResultArtifact from '../canvas/blocks/artifacts/ToolResultArtifact';
import ExecArtifacts from '../canvas/blocks/artifacts/ExecArtifacts';

export default function ChatMessageList() {
  const { messages, isStreaming, error, clearError } =
    useChatStore();
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
      {messages.map((msg, i) =>
        msg.role === 'error' ? (
          // Inline, destructive-styled failure entry for a confirmed action
          // that errored server-side (GH #60). Lives in the transcript at the
          // failure point, scrolling with history — not the dismissible banner.
          <div key={msg.id || i} className="flex justify-start">
            <div className="max-w-[720px] rounded-xl border border-destructive/20 bg-destructive/10 px-4 py-3 text-sm leading-relaxed text-destructive">
              {msg.content}
            </div>
          </div>
        ) : (
        <div key={msg.id || i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
          <div
            className={`max-w-[720px] rounded-xl px-4 py-3 text-sm leading-relaxed ${
              msg.role === 'user'
                ? 'bg-primary text-primary-foreground'
                : 'bg-muted/60 text-foreground'
            }`}
          >
            {/* Tool calls */}
            {msg.toolCalls && msg.toolCalls.length > 0 && (
              <div className="mb-2.5 space-y-1">
                {msg.toolCalls.map((tc, j) => (
                  <div key={j} className="flex items-center gap-1.5 text-xs text-muted-foreground font-mono">
                    {tc.status === 'running' ? (
                      <span className="inline-block w-1.5 h-1.5 rounded-full bg-warning animate-pulse" />
                    ) : (
                      <span className="inline-block w-1.5 h-1.5 rounded-full bg-success" />
                    )}
                    <span>{tc.tool}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Typed tool-result artifacts (table / chart / quote-card) */}
            {msg.toolCalls && msg.toolCalls.some((tc) => tc.render_hint && tc.status === 'done') && (
              <div className="mb-2.5 space-y-2">
                {msg.toolCalls
                  .filter((tc) => tc.render_hint && tc.status === 'done')
                  .map((tc, j) => (
                    <ToolResultArtifact key={`art-${j}`} toolCall={tc} />
                  ))}
              </div>
            )}

            {/* execute_python artifacts (chart / table / report files) */}
            {msg.toolCalls &&
              msg.toolCalls
                .filter((tc) => tc.tool === 'execute_python' && tc.status === 'done')
                .map((tc, j) => <ExecArtifacts key={`exec-${j}`} toolCall={tc} />)}

            {/* Content */}
            <div className={`prose prose-sm max-w-none dark:prose-invert ${
                msg.role === 'user' ? 'prose-invert' : ''
              }`}>
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
            </div>

            {/* Streaming cursor */}
            {msg.role === 'assistant' && isStreaming && i === messages.length - 1 && (
              <span className="inline-block w-2 h-4 bg-primary/60 animate-pulse ml-0.5 rounded-sm" />
            )}

            {/* Send-to-AI attachment chip (user messages only) */}
            {msg.role === 'user' && msg.metadata?.component_context && (
              <AttachmentChip context={msg.metadata.component_context} />
            )}
          </div>
        </div>
        )
      )}

      {/* Error */}
      {error && (
        <div className="max-w-[720px] mx-auto bg-destructive/10 border border-destructive/20 rounded-xl p-4">
          <p className="text-sm text-destructive">{error}</p>
          <button onClick={clearError} className="text-xs text-destructive/70 hover:text-destructive mt-1 transition-colors duration-fast">
            Dismiss
          </button>
        </div>
      )}

      <div ref={messagesEndRef} />
    </div>
  );
}

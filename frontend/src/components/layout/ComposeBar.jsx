import { useState, useRef, useEffect } from 'react';
import useChatStore from '../../stores/chatStore';
import useAIContextStore from '../../stores/aiContextStore';
import { ArrowUp, Square, X } from 'lucide-react';
import CompositionChips from '../composer/CompositionChips';

export default function ComposeBar({ compact = false, startNewThread = false }) {
  const {
    messages,
    isStreaming,
    sendMessage,
    stopStreaming,
    clearMessages,
    selectedAgent,
    setSelectedAgent,
    selectedModel,
    setSelectedModel,
    selectedSkills,
    selectedInstructions,
    selectedMcpServers,
    setSelectedSkills,
    setSelectedInstructions,
    setSelectedMcpServers,
    composerDraft,
    setComposerDraft,
  } = useChatStore();
  const { attachedContexts, clearContexts, detachContext } = useAIContextStore();
  const [focused, setFocused] = useState(false); // P5 (#116): shortcut hints on focus only
  const textareaRef = useRef(null);

  const input = composerDraft;
  const setInput = setComposerDraft;

  // Auto-resize textarea
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 200) + 'px';
  }, [input]);

  const handleSubmit = async (e) => {
    e?.preventDefault();
    if (!input.trim() || isStreaming) return;
    const content = input.trim();
    const context =
      attachedContexts.length > 0 ? { data: { attachedContexts } } : null;
    const chosenMcpServers = selectedMcpServers;
    setInput('');
    clearContexts();
    if (startNewThread && messages.length > 0) {
      clearMessages();
      if (Array.isArray(chosenMcpServers)) {
        setSelectedMcpServers(chosenMcpServers);
      }
    }
    await sendMessage(content, context);
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
    if (e.key === 'Escape') {
      if (input.length > 0) {
        setInput('');
        return;
      }
      if (attachedContexts.length > 0) {
        clearContexts();
      }
    }
  };

  // P5 (#116, finding 7): one stable placeholder (plus a streaming status),
  // not a string that rotates with attachment count.
  const placeholder = isStreaming ? 'Analyzing…' : 'Ask anything about your portfolio…';

  return (
    <div
      className={`shrink-0 border-t border-border/80 bg-surface-1/85 backdrop-blur-xl ${
        compact ? 'px-3.5 py-2.5' : 'px-5 py-3'
      }`}
    >
      <div className={`${compact ? '' : 'max-w-[840px] mx-auto'} flex flex-col gap-2`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CompositionChips
            agent={selectedAgent}
            onAgentChange={setSelectedAgent}
            model={selectedModel}
            onModelChange={setSelectedModel}
            skills={selectedSkills}
            instructions={selectedInstructions}
            mcpServers={selectedMcpServers}
            onToolsChange={(s, i, m) => {
              setSelectedSkills(s);
              setSelectedInstructions(i);
              if (m !== undefined) setSelectedMcpServers(m);
            }}
            disabled={isStreaming}
          />
          {attachedContexts.length > 0 && (
            <button
              type="button"
              onClick={clearContexts}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground hover:text-foreground transition-colors"
            >
              <X className="h-3 w-3" />
              Clear attachments
            </button>
          )}
        </div>

        {attachedContexts.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {attachedContexts.map((ctx) => (
              <span
                key={ctx.id}
                className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/12 px-2.5 py-1 text-[11px] text-primary"
              >
                <span className="font-medium">{ctx.label}</span>
                <button
                  type="button"
                  onClick={() => detachContext(ctx.id)}
                  className="text-primary/70 hover:text-primary"
                  aria-label={`Remove ${ctx.label}`}
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        <form
          onSubmit={handleSubmit}
          className="surface-card relative flex items-end gap-2 rounded-xl px-3.5 py-2.5 focus-within:ring-2 focus-within:ring-primary/25 focus-within:border-primary/60 transition-all duration-fast"
        >
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            placeholder={placeholder}
            disabled={isStreaming}
            rows={1}
            className="flex-1 bg-transparent text-[13.5px] text-foreground placeholder:text-muted-foreground/70 resize-none outline-none disabled:opacity-50 leading-relaxed max-h-[200px]"
          />
          {isStreaming ? (
            <button
              type="button"
              onClick={stopStreaming}
              className="shrink-0 w-8 h-8 flex items-center justify-center rounded-lg bg-destructive/90 hover:bg-destructive text-destructive-foreground shadow-sm transition-all duration-fast active:scale-[0.96]"
              aria-label="Stop response"
              title="Stop response"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="shrink-0 w-8 h-8 flex items-center justify-center rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground shadow-sm transition-all duration-fast disabled:opacity-30 disabled:hover:bg-primary active:scale-[0.96]"
              aria-label="Send message"
            >
              <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
            </button>
          )}
        </form>

        <div className="flex flex-wrap items-center justify-between text-[10.5px] text-muted-foreground/70 min-h-[1rem]">
          <span>{focused ? 'Shift+Enter for new line · Esc clears input & attachments' : ''}</span>
          <span className="font-mono tabular-nums">
            {attachedContexts.length > 0
              ? `${attachedContexts.length} attachment${attachedContexts.length > 1 ? 's' : ''} ready`
              : 'No attachments'}
          </span>
        </div>
      </div>
    </div>
  );
}

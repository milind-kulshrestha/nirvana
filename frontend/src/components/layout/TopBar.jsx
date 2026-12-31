import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import useChatStore from '../../stores/chatStore';
import useLayoutStore from '../../stores/layoutStore';
import {
  ChevronDown,
  Plus,
  Trash2,
  MessageSquare,
  Sparkles,
  MessagesSquare,
  Brain,
  ArrowLeft,
} from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
} from '../ui/dropdown-menu';
import ContextChipPicker from '../topbar/ContextChipPicker';

const VIEW_TABS = [
  { key: 'desk', label: 'Desk', icon: Sparkles },
  { key: 'thread', label: 'Thread', icon: MessagesSquare },
];

export default function TopBar({
  activeView = 'desk',
  onViewChange,
  hasThread = false,
}) {
  const navigate = useNavigate();
  const {
    conversations,
    currentConversationId,
    selectedModel,
    tokenUsage,
    isStreaming,
    loadConversations,
    createConversation,
    selectConversation,
    deleteConversation,
  } = useChatStore();

  const [showConversations, setShowConversations] = useState(false);

  const CONTEXT_WINDOWS = {
    'anthropic/claude-sonnet-4-6': 200000,
    'anthropic/claude-sonnet-4.6': 200000,
    'anthropic/claude-opus-4-6': 200000,
    'anthropic/claude-opus-4.6': 200000,
    'anthropic/claude-haiku-4-5-20251001': 200000,
    'anthropic/claude-haiku-4.5': 200000,
    'openai/gpt-6-astra': 1050000,
    'openai/gpt-4.1': 1047576,
    'openai/gpt-4.1-mini': 1047576,
    'openai/gpt-4.1-nano': 1047576,
    'openai/gpt-4o': 128000,
    'openai/gpt-4o-mini': 128000,
    'openai/o3': 200000,
    'openai/o4-mini': 200000,
    'meta-llama/llama-3.3-70b-instruct': 128000,
    'gpt-4o': 128000,
    'gpt-4o-mini': 128000,
    'gemini/gemini-2.0-flash': 1048576,
    'gemini/gemini-1.5-pro': 2097152,
    'groq/llama-3.3-70b-versatile': 128000,
  };
  const normalizedModel = (selectedModel || '').replace(/^openrouter\//, '');

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const currentConv = conversations.find((c) => c.id === currentConversationId);
  const displayName = currentConv?.short_name || 'New Thread';

  const handleNewThread = async () => {
    await createConversation();
    setShowConversations(false);
  };

  // Token usage indicator
  const maxTokens =
    CONTEXT_WINDOWS[selectedModel] || CONTEXT_WINDOWS[normalizedModel] || 200000;
  const usedTokens = tokenUsage ? (tokenUsage.input_tokens || 0) + (tokenUsage.output_tokens || 0) : 0;
  const pct = maxTokens > 0 ? Math.min((usedTokens / maxTokens) * 100, 100) : 0;
  const fmt = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

  const memoryDrawerOpen = useLayoutStore((s) => s.memoryDrawerOpen);
  const openMemoryDrawer = useLayoutStore((s) => s.openMemoryDrawer);
  const closeMemoryDrawer = useLayoutStore((s) => s.closeMemoryDrawer);
  const handoffReturnPath = useLayoutStore((s) => s.handoffReturnPath);
  const handoffReturnLabel = useLayoutStore((s) => s.handoffReturnLabel);
  const clearHandoffReturn = useLayoutStore((s) => s.clearHandoffReturn);
  const hasConversation = currentConversationId != null;

  return (
    <div className="glass-bar relative z-20 grid grid-cols-[minmax(0,2.2fr)_auto_minmax(0,1.8fr)] items-center gap-3 h-11 px-4 border-b border-border/80 shrink-0">
      {/* Left: Return breadcrumb + Conversation selector + context chips */}
      <div className="flex items-center gap-2 min-w-0 text-xs text-muted-foreground/80">
        {handoffReturnPath && (
          <button
            type="button"
            onClick={() => {
              const target = handoffReturnPath;
              clearHandoffReturn();
              navigate(target);
            }}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-primary/12 text-primary ring-1 ring-inset ring-primary/25 hover:bg-primary/20 text-[11px] font-medium transition-colors shrink-0"
            title={`Return to ${handoffReturnLabel || 'previous page'}`}
          >
            <ArrowLeft className="h-3 w-3" />
            <span className="hidden sm:inline">{handoffReturnLabel || 'Back'}</span>
          </button>
        )}

        <div className="shrink-0">
          <DropdownMenu open={showConversations} onOpenChange={setShowConversations}>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label="Select conversation"
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[12.5px] font-medium text-foreground hover:bg-accent/70 transition-colors duration-fast"
              >
                <MessageSquare className="h-3.5 w-3.5 text-primary/80" />
                <span className="max-w-[200px] truncate">{displayName}</span>
                <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>

            <DropdownMenuContent
              align="start"
              sideOffset={6}
              className="w-72 p-0 bg-popover border border-border/90 rounded-xl shadow-xl overflow-hidden"
            >
              <div className="p-2 border-b border-border/80">
                <button
                  type="button"
                  onClick={handleNewThread}
                  className="flex items-center gap-2 w-full px-3 py-2 text-xs font-semibold text-primary hover:bg-primary/10 rounded-lg transition-colors duration-fast"
                >
                  <Plus className="h-3.5 w-3.5" />
                  New Thread
                </button>
              </div>
              <div className="max-h-64 overflow-y-auto divide-y divide-border/40">
                {conversations.length === 0 ? (
                  <p className="text-xs text-muted-foreground p-3">No conversations yet</p>
                ) : (
                  conversations.map((conv) => (
                    <div
                      key={conv.id}
                      className={`group flex items-center justify-between px-3 py-2 hover:bg-accent/60 cursor-pointer text-xs transition-colors duration-fast ${
                        conv.id === currentConversationId
                          ? 'bg-primary/[0.08] text-primary'
                          : 'text-foreground'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          selectConversation(conv.id);
                          setShowConversations(false);
                        }}
                        className="flex-1 min-w-0 truncate text-left"
                      >
                        <span className="font-mono text-[11px] font-semibold mr-2">
                          {conv.short_name || `C${conv.id}`}
                        </span>
                        <span className="text-muted-foreground truncate">
                          {conv.title || 'Untitled'}
                        </span>
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${conv.title || conv.short_name || 'conversation'}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteConversation(conv.id);
                        }}
                        className="text-muted-foreground hover:text-destructive ml-2 p-1 transition-colors duration-fast opacity-0 group-hover:opacity-100"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        <ContextChipPicker />
      </div>

      {/* Center: Desk / Thread switcher */}
      {onViewChange && (
        <div
          role="tablist"
          aria-label="Desk view switcher"
          className="flex items-center justify-center gap-0.5 bg-secondary/80 rounded-lg p-0.5 border border-border/70"
        >
          {VIEW_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = activeView === tab.key;
            const disabled = tab.key === 'thread' && !hasThread;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={active}
                disabled={disabled}
                title={
                  disabled
                    ? 'Start or select a conversation to view thread'
                    : tab.key === 'desk'
                      ? 'Companion Desk overview'
                      : 'Active thread'
                }
                onClick={() => onViewChange(tab.key)}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11.5px] font-medium transition-all duration-fast disabled:opacity-40 disabled:cursor-not-allowed ${
                  active
                    ? 'bg-card text-foreground shadow-sm ring-1 ring-inset ring-border/70'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Icon className={`h-3 w-3 ${active ? 'text-primary' : ''}`} />
                {tab.label}
                {tab.key === 'thread' && isStreaming && !active && (
                  <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Right: token usage + thread memory */}
      <div className="flex items-center justify-end gap-2.5">
        {tokenUsage && usedTokens > 0 && (
          <div
            className="flex items-center gap-1.5 text-[10.5px] font-mono text-muted-foreground tabular-nums"
            title={`Context usage: ${usedTokens.toLocaleString()} / ${maxTokens.toLocaleString()} tokens`}
          >
            <div className="w-16 h-1.5 bg-secondary rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  pct > 80 ? 'bg-destructive' : pct > 50 ? 'bg-warning' : 'bg-primary'
                }`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <span>{fmt(usedTokens)}</span>
          </div>
        )}

        <button
          type="button"
          onClick={() => (memoryDrawerOpen ? closeMemoryDrawer() : openMemoryDrawer())}
          disabled={!hasConversation}
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11.5px] font-medium transition-colors duration-fast disabled:opacity-40 disabled:cursor-not-allowed ${
            memoryDrawerOpen
              ? 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/30'
              : 'text-muted-foreground hover:text-foreground hover:bg-accent/70'
          }`}
          title={hasConversation ? 'Thread memory' : 'Start a conversation to view memory'}
        >
          <Brain className="h-3.5 w-3.5" />
          Memory
        </button>
      </div>
    </div>
  );
}

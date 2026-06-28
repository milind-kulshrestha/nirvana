import { useState, useEffect } from 'react';
import useChatStore from '../../stores/chatStore';
import useLayoutStore from '../../stores/layoutStore';
import { ChevronDown, Plus, Trash2, MessageSquare, LayoutGrid, MessageCircle, Brain } from 'lucide-react';
import ContextChips from '../topbar/ContextChips';
import ContextChipPicker from '../topbar/ContextChipPicker';

const MODE_TABS = [
  { key: 'canvas', label: 'Canvas', icon: LayoutGrid },
  { key: 'chat', label: 'Chat', icon: MessageCircle },
];

export default function TopBar({ mode = 'canvas', onModeChange }) {
  const {
    conversations,
    currentConversationId,
    selectedModel,
    tokenUsage,
    loadConversations,
    createConversation,
    selectConversation,
    deleteConversation,
  } = useChatStore();

  const [showConversations, setShowConversations] = useState(false);

  const CONTEXT_WINDOWS = {
    'anthropic/claude-sonnet-4-6': 200000,
    'anthropic/claude-opus-4-6': 200000,
    'anthropic/claude-haiku-4-5-20251001': 200000,
    'gpt-4o': 128000,
    'gpt-4o-mini': 128000,
    'gemini/gemini-2.0-flash': 1048576,
    'gemini/gemini-1.5-pro': 2097152,
    'groq/llama-3.3-70b-versatile': 128000,
  };

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const currentConv = conversations.find((c) => c.id === currentConversationId);
  const displayName = currentConv?.short_name || 'New Analysis';

  const handleNewChat = async () => {
    await createConversation();
    setShowConversations(false);
  };

  // Token usage indicator
  const maxTokens = CONTEXT_WINDOWS[selectedModel] || 200000;
  const usedTokens = tokenUsage ? (tokenUsage.input_tokens || 0) + (tokenUsage.output_tokens || 0) : 0;
  const pct = maxTokens > 0 ? Math.min((usedTokens / maxTokens) * 100, 100) : 0;
  const fmt = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

  const memoryDrawerOpen = useLayoutStore((s) => s.memoryDrawerOpen);
  const openMemoryDrawer = useLayoutStore((s) => s.openMemoryDrawer);
  const closeMemoryDrawer = useLayoutStore((s) => s.closeMemoryDrawer);
  const hasConversation = currentConversationId != null;

  return (
    <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_minmax(0,1.8fr)] items-center gap-4 h-12 px-5 border-b border-border/60 bg-surface/20 backdrop-blur-sm shrink-0 shadow-[0_-1px_0_rgba(255,255,255,0.02)]">
      {/* Left: Conversation selector + context chips */}
      <div className="flex items-center gap-2 min-w-0 text-xs text-muted-foreground/80">
      <div className="relative shrink-0">
        <button
          onClick={() => setShowConversations(!showConversations)}
          className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-sm font-medium text-foreground hover:bg-muted transition-colors duration-fast"
        >
          <MessageSquare className="h-3.5 w-3.5 text-muted-foreground" />
          <span className="max-w-[240px] truncate">{displayName}</span>
          <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
        </button>

        {showConversations && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setShowConversations(false)} />
            <div className="absolute top-full left-0 mt-1 z-50 w-72 bg-popover border border-border rounded-xl shadow-lg overflow-hidden">
              <div className="p-2 border-b border-border">
                <button
                  onClick={handleNewChat}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-primary hover:bg-primary/5 rounded-lg transition-colors duration-fast"
                >
                  <Plus className="h-3.5 w-3.5" />
                  New Analysis
                </button>
              </div>
              <div className="max-h-64 overflow-y-auto">
                {conversations.length === 0 ? (
                  <p className="text-sm text-muted-foreground p-3">No conversations yet</p>
                ) : (
                  conversations.map((conv) => (
                    <div
                      key={conv.id}
                      className={`flex items-center justify-between px-3 py-2 hover:bg-muted cursor-pointer text-sm transition-colors duration-fast ${
                        conv.id === currentConversationId ? 'bg-primary/5 text-primary' : 'text-foreground'
                      }`}
                    >
                      <span
                        onClick={() => {
                          selectConversation(conv.id);
                          setShowConversations(false);
                        }}
                        className="flex-1 min-w-0"
                      >
                        <span className="font-mono text-xs font-semibold mr-2">
                          {conv.short_name || `C${conv.id}`}
                        </span>
                        <span className="text-muted-foreground truncate">
                          {conv.title || 'Untitled'}
                        </span>
                      </span>
                      <button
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
            </div>
          </>
        )}
      </div>
      <ContextChips />
      <ContextChipPicker />
      </div>

      {/* Center: Mode tabs */}
      {onModeChange && (
        <div className="flex items-center justify-center gap-1 bg-muted/20 rounded-lg px-1 py-0.5 border border-border/40">
          {MODE_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = mode === tab.key;
            return (
              <button
                key={tab.key}
                onClick={() => onModeChange(tab.key)}
                className={`flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-all duration-fast ${
                  active
                    ? 'bg-background shadow-sm text-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Icon className="h-3 w-3" />
                {tab.label}
              </button>
            );
          })}
        </div>
      )}

      {/* Right: token usage */}
      <div className="flex items-center justify-end gap-3">
        {/* Token usage */}
        {tokenUsage && usedTokens > 0 && (
          <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground tabular-nums">
            <div className="w-16 h-1 bg-muted rounded-full overflow-hidden">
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

        {/* Thread-memory drawer */}
        <button
          onClick={() => (memoryDrawerOpen ? closeMemoryDrawer() : openMemoryDrawer())}
          disabled={!hasConversation}
          className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors duration-fast disabled:opacity-40 disabled:cursor-not-allowed ${
            memoryDrawerOpen
              ? 'bg-primary/10 text-primary'
              : 'text-muted-foreground hover:text-foreground hover:bg-muted'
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

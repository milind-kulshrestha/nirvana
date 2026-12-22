import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import useChatStore from '../../stores/chatStore';
import useLayoutStore from '../../stores/layoutStore';
import {
  ChevronDown,
  Plus,
  Trash2,
  MessageSquare,
  LayoutGrid,
  MessageCircle,
  Brain,
  ArrowLeft,
} from 'lucide-react';
import ContextChipPicker from '../topbar/ContextChipPicker';

const MODE_TABS = [
  { key: 'canvas', label: 'Canvas', icon: LayoutGrid },
  { key: 'chat', label: 'Chat', icon: MessageCircle },
];

export default function TopBar({ mode = 'canvas', onModeChange }) {
  const navigate = useNavigate();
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
  const handoffReturnPath = useLayoutStore((s) => s.handoffReturnPath);
  const handoffReturnLabel = useLayoutStore((s) => s.handoffReturnLabel);
  const clearHandoffReturn = useLayoutStore((s) => s.clearHandoffReturn);
  const hasConversation = currentConversationId != null;

  return (
    <div className="glass-bar grid grid-cols-[minmax(0,2.2fr)_auto_minmax(0,1.8fr)] items-center gap-3 h-11 px-4 border-b border-border/80 shrink-0">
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

        <div className="relative shrink-0">
          <button
            onClick={() => setShowConversations(!showConversations)}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[12.5px] font-medium text-foreground hover:bg-accent/70 transition-colors duration-fast"
          >
            <MessageSquare className="h-3.5 w-3.5 text-primary/80" />
            <span className="max-w-[200px] truncate">{displayName}</span>
            <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
          </button>

          {showConversations && (
            <>
              <div className="fixed inset-0 z-40" onClick={() => setShowConversations(false)} />
              <div className="absolute top-full left-0 mt-1.5 z-50 w-72 bg-popover border border-border/90 rounded-xl shadow-xl overflow-hidden">
                <div className="p-2 border-b border-border/80">
                  <button
                    onClick={handleNewChat}
                    className="flex items-center gap-2 w-full px-3 py-2 text-xs font-semibold text-primary hover:bg-primary/10 rounded-lg transition-colors duration-fast"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    New Analysis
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
                        <span
                          onClick={() => {
                            selectConversation(conv.id);
                            setShowConversations(false);
                          }}
                          className="flex-1 min-w-0 truncate"
                        >
                          <span className="font-mono text-[11px] font-semibold mr-2">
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
        <ContextChipPicker />
      </div>

      {/* Center: Mode tabs */}
      {onModeChange && (
        <div className="flex items-center justify-center gap-0.5 bg-secondary/80 rounded-lg p-0.5 border border-border/70">
          {MODE_TABS.map((tab) => {
            const Icon = tab.icon;
            const active = mode === tab.key;
            return (
              <button
                key={tab.key}
                onClick={() => onModeChange(tab.key)}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11.5px] font-medium transition-all duration-fast ${
                  active
                    ? 'bg-card text-foreground shadow-sm ring-1 ring-inset ring-border/70'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Icon className={`h-3 w-3 ${active ? 'text-primary' : ''}`} />
                {tab.label}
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

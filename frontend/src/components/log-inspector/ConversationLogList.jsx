import { useState, useMemo } from 'react';
import { Search, MessageSquare, DollarSign, Wrench, Clock } from 'lucide-react';
import useLogStore from '../../stores/logStore';
import { formatCost } from './formatCost';

function formatDate(ts) {
  if (!ts) return '';
  try {
    const d = new Date(ts);
    const now = new Date();
    const diffMs = now - d;
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return 'just now';
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays < 7) return `${diffDays}d ago`;
    return d.toLocaleDateString();
  } catch {
    return '';
  }
}

export default function ConversationLogList() {
  const conversations = useLogStore((s) => s.conversations);
  const loading = useLogStore((s) => s.conversationsLoading);
  const selectedId = useLogStore((s) => s.selectedConversationId);
  const fetchLog = useLogStore((s) => s.fetchLog);
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    if (!query.trim()) return conversations;
    const q = query.toLowerCase();
    return conversations.filter(
      (c) =>
        (c.short_name || '').toLowerCase().includes(q) ||
        (c.title || '').toLowerCase().includes(q) ||
        String(c.conversation_id).includes(q)
    );
  }, [conversations, query]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-40 text-muted-foreground/50">
        <Clock className="h-4 w-4 animate-spin mr-2" />
        <span className="text-xs">Loading...</span>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full">
      {/* Search */}
      <div className="px-3 pb-2">
        <div className="flex items-center gap-2 px-2.5 py-1.5 bg-card rounded-lg border border-border/80 focus-within:ring-2 focus-within:ring-primary/30 focus-within:border-primary/50 transition-all">
          <Search className="h-3.5 w-3.5 text-muted-foreground/70 shrink-0" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search traces…"
            className="flex-1 bg-transparent text-xs text-foreground placeholder:text-muted-foreground/60 outline-none"
          />
        </div>
      </div>

      {/* List */}
      <div className="flex-1 overflow-y-auto space-y-px px-1.5">
        {filtered.length === 0 && (
          <div className="flex flex-col items-center justify-center h-32 text-muted-foreground/50">
            <MessageSquare className="h-5 w-5 mb-2" />
            <p className="text-xs">No logs found</p>
          </div>
        )}
        {filtered.map((c) => {
          const isActive = selectedId === c.conversation_id;
          return (
            <button
              key={c.conversation_id}
              onClick={() => fetchLog(c.conversation_id)}
              className={`relative w-full text-left px-3 py-2.5 rounded-lg transition-all duration-fast overflow-hidden ${
                isActive
                  ? 'bg-primary/[0.10] ring-1 ring-inset ring-primary/25'
                  : 'hover:bg-accent/60'
              }`}
            >
              {isActive && (
                <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-primary" />
              )}
              <div className="flex items-center justify-between mb-1">
                <span
                  className={`text-xs font-mono font-semibold shrink-0 ${
                    isActive ? 'text-primary' : 'text-foreground'
                  }`}
                >
                  {c.short_name || `C${c.conversation_id}`}
                </span>
                <span className="text-[10px] font-mono tabular-nums text-muted-foreground/70 shrink-0 ml-2">
                  {formatDate(c.last_ts)}
                </span>
              </div>
              <div className="text-xs text-muted-foreground truncate mb-1.5">
                {c.title || `Conversation ${c.conversation_id}`}
              </div>
              <div className="flex items-center gap-3 font-mono tabular-nums text-[10px] text-muted-foreground/75">
                <span className="flex items-center gap-0.5">
                  <Wrench className="h-2.5 w-2.5" />
                  {c.total_tool_calls || 0}
                </span>
                <span className="flex items-center gap-0.5">
                  <DollarSign className="h-2.5 w-2.5" />
                  {formatCost(c.total_cost, 3)}
                </span>
                <span>
                  {((c.total_input_tokens || 0) + (c.total_output_tokens || 0)).toLocaleString()} tok
                </span>
                <span>{c.event_count} events</span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

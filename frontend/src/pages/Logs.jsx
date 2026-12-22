import { useEffect } from 'react';
import { Eye, EyeOff, ScrollText } from 'lucide-react';
import useLogStore from '../stores/logStore';
import ConversationLogList from '../components/log-inspector/ConversationLogList';
import LogTimeline from '../components/log-inspector/LogTimeline';
import UsageInsights from '../components/log-inspector/UsageInsights';

export default function Logs() {
  const fetchConversations = useLogStore((s) => s.fetchConversations);
  const detailed = useLogStore((s) => s.detailedView);
  const toggleDetailed = useLogStore((s) => s.toggleDetailedView);
  const selectedId = useLogStore((s) => s.selectedConversationId);

  useEffect(() => {
    fetchConversations();
  }, [fetchConversations]);

  return (
    <div className="flex h-full bg-background">
      {/* Left panel — conversation list */}
      <div className="w-76 sm:w-80 border-r border-border/80 bg-surface-1 flex flex-col shrink-0">
        <div className="flex items-center justify-between h-12 px-4 border-b border-border/80 shrink-0">
          <div className="flex items-center gap-2">
            <ScrollText className="h-3.5 w-3.5 text-primary" />
            <h1 className="text-[11px] font-semibold uppercase tracking-[0.09em] text-foreground">
              Agent Logs
            </h1>
          </div>
          <span className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
            Telemetry
          </span>
        </div>
        <UsageInsights />
        <div className="flex-1 overflow-hidden pt-2">
          <ConversationLogList />
        </div>
      </div>

      {/* Right panel — event timeline */}
      <div className="flex-1 min-w-0 flex flex-col obsidian-grid-bg">
        <div className="glass-bar flex items-center justify-between h-12 px-4 border-b border-border/80 shrink-0">
          <span className="text-[11.5px] font-mono tabular-nums text-muted-foreground">
            {selectedId ? `Trace #${selectedId}` : 'Select a session to inspect execution trace'}
          </span>
          {selectedId && (
            <button
              type="button"
              onClick={toggleDetailed}
              className="flex items-center gap-1.5 h-7 px-2.5 rounded-lg text-[11.5px] font-medium transition-all bg-secondary/80 border border-border/80 hover:bg-accent hover:border-primary/40 text-foreground active:scale-[0.98]"
              title={detailed ? 'Switch to compact view' : 'Switch to detailed view'}
            >
              {detailed ? (
                <>
                  <Eye className="h-3 w-3 text-primary" />
                  Detailed
                </>
              ) : (
                <>
                  <EyeOff className="h-3 w-3 text-muted-foreground" />
                  Compact
                </>
              )}
            </button>
          )}
        </div>

        <div className="flex-1 overflow-hidden">
          <LogTimeline />
        </div>
      </div>
    </div>
  );
}

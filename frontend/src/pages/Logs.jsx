import { useEffect } from 'react';
import { Eye, EyeOff } from 'lucide-react';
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
      <div className="w-72 border-r border-border flex flex-col shrink-0">
        <div className="flex items-center justify-between h-14 px-4 border-b border-border shrink-0">
          <h1 className="text-sm font-semibold text-foreground">Agent Logs</h1>
        </div>
        <UsageInsights />
        <div className="flex-1 overflow-hidden pt-2">
          <ConversationLogList />
        </div>
      </div>

      {/* Right panel — event timeline */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Toolbar */}
        <div className="flex items-center justify-between h-14 px-4 border-b border-border shrink-0">
          <div />
          {selectedId && (
            <button
              onClick={toggleDetailed}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors bg-muted/60 hover:bg-muted text-muted-foreground hover:text-foreground"
              title={detailed ? 'Switch to compact view' : 'Switch to detailed view'}
            >
              {detailed ? (
                <>
                  <Eye className="h-3 w-3" />
                  Detailed
                </>
              ) : (
                <>
                  <EyeOff className="h-3 w-3" />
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

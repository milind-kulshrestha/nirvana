import { useEffect, useState } from 'react';
import useChatStore from '../../stores/chatStore';
import { idleSeconds } from '../../lib/streamIdle';

// Heartbeat for a live turn: the model can think or stream a tool call for a
// minute with nothing else to show (C186/C187). Never leave a blank screen.
export default function WorkingIndicator() {
  const isStreaming = useChatStore((s) => s.isStreaming);
  const lastEventAt = useChatStore((s) => s.lastEventAt);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!isStreaming) return undefined;
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [isStreaming]);

  const secs = isStreaming ? idleSeconds(now, lastEventAt) : null;
  if (secs == null) return null;
  return (
    <div className="pl-2 sm:pl-4 inline-flex items-center gap-2 text-[11px] text-muted-foreground" role="status">
      <span className="inline-block w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
      Working — waiting on the model · {secs}s
    </div>
  );
}

import { useState } from 'react';
import useChatStore from '../stores/chatStore';
import ChatMessageList from '../components/chat/ChatMessageList';
import CanvasStream from '../components/canvas/CanvasStream';
import WelcomeState from '../components/canvas/WelcomeState';
import ThreadMemoryDrawer from '../components/canvas/ThreadMemoryDrawer';
import TopBar from '../components/layout/TopBar';
import ComposeBar from '../components/layout/ComposeBar';
import PendingActionsBar from '../components/chat/PendingActionsBar';

export default function AgentHub() {
  // Select atomically — a selector returning a new object literal would create
  // an unstable useSyncExternalStore snapshot under Zustand v5 and loop forever
  // ("Maximum update depth exceeded"). Use useShallow if you ever need an object.
  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const [mode, setMode] = useState('canvas'); // 'chat' | 'canvas'
  const hasMessages = messages.length > 0 || isStreaming;

  return (
    <div className="flex flex-col h-full">
      <TopBar mode={mode} onModeChange={setMode} />
      {hasMessages ? (
        mode === 'canvas' ? <CanvasStream /> : <ChatMessageList />
      ) : (
        <WelcomeState />
      )}

      <PendingActionsBar />
      <ComposeBar />
      <ThreadMemoryDrawer />
    </div>
  );
}

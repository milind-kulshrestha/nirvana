import useChatStore from '../stores/chatStore';
import useCanvasStore from '../stores/canvasStore';
import useLayoutStore from '../stores/layoutStore';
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
  const loadingMessages = useChatStore((s) => s.loadingMessages);
  const blocks = useCanvasStore((s) => s.blocks);
  const deskView = useLayoutStore((s) => s.deskView);
  const setDeskView = useLayoutStore((s) => s.setDeskView);

  const hasUserNotes = blocks.some((b) => !b.sourceMessageId);
  const hasThread = messages.length > 0 || isStreaming || loadingMessages || hasUserNotes;
  const showingThread = deskView === 'thread' && hasThread;

  return (
    <div className="flex flex-col h-full">
      <TopBar
        activeView={showingThread ? 'thread' : 'desk'}
        onViewChange={setDeskView}
        hasThread={hasThread}
      />
      {showingThread ? <CanvasStream /> : <WelcomeState />}

      <PendingActionsBar />
      <ComposeBar startNewThread={!showingThread} />
      <ThreadMemoryDrawer />
    </div>
  );
}

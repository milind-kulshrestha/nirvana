import { useNavigate } from 'react-router-dom';
import useChatStore from '../stores/chatStore';
import useAIContextStore from '../stores/aiContextStore';

/**
 * Sends a dashboard component snapshot to the agent in a *new* thread.
 *
 * Flow:
 *   1. Capture the registered serializer output for `componentId`.
 *   2. Reset the chat (so we don't append to whichever thread happened to
 *      be open) and navigate to the AgentHub.
 *   3. Send the message with the captured context — the backend creates
 *      a new conversation since `currentConversationId` is now null.
 */
export default function SendToAIButton({ componentId, label = 'Ask AI' }) {
  const sendMessage = useChatStore((s) => s.sendMessage);
  const clearMessages = useChatStore((s) => s.clearMessages);
  const captureComponent = useAIContextStore((s) => s.captureComponent);
  const navigate = useNavigate();

  const handleClick = async (e) => {
    e.stopPropagation();

    const context = await captureComponent(componentId);
    if (!context) return;

    // Start a fresh thread so this snapshot becomes the first user message.
    clearMessages();
    navigate('/');

    const subject =
      context.data?.symbol
      || context.data?.watchlist_name
      || context.data?.label
      || context.data?.type
      || 'this component';
    await sendMessage(`Analyze ${subject}`, context);
  };

  return (
    <button
      onClick={handleClick}
      className="inline-flex items-center gap-1 text-xs text-primary hover:text-primary/80 bg-background hover:bg-primary/5 border border-primary/20 rounded-full px-2 py-0.5 shadow-sm transition-colors duration-fast"
      title={label}
    >
      <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9.75 3.104v5.714a2.25 2.25 0 01-.659 1.591L5 14.5M9.75 3.104c-.251.023-.501.05-.75.082m.75-.082a24.301 24.301 0 014.5 0m0 0v5.714c0 .597.237 1.17.659 1.591L19.8 15.3M14.25 3.104c.251.023.501.05.75.082" />
      </svg>
      AI
    </button>
  );
}

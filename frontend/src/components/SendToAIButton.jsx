import { useNavigate } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import useChatStore from '../stores/chatStore';
import useAIContextStore from '../stores/aiContextStore';

/**
 * Sends a dashboard component snapshot to the agent in a *new* thread.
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
      type="button"
      onClick={handleClick}
      className="inline-flex items-center gap-1.5 h-7 text-[11.5px] font-semibold text-primary bg-primary/15 hover:bg-primary/25 ring-1 ring-inset ring-primary/30 rounded-lg px-2.5 transition-all duration-fast active:scale-[0.98]"
      title={label}
    >
      <Sparkles className="w-3 h-3" />
      Ask AI
    </button>
  );
}

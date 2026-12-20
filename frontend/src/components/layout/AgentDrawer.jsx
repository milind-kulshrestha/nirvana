import { useLocation, useNavigate } from 'react-router-dom';
import { Bot, Maximize2, Plus, Sparkles, X } from 'lucide-react';
import useLayoutStore from '../../stores/layoutStore';
import useChatStore from '../../stores/chatStore';
import useKeyboardShortcuts from '../../hooks/useKeyboardShortcuts';
import CanvasStream from '../canvas/CanvasStream';
import PendingActionsBar from '../chat/PendingActionsBar';
import ComposeBar from './ComposeBar';

const PAGE_PROMPTS = {
  '/watchlists': [
    'Which tickers on my watchlists have the strongest momentum setups?',
    'Flag any watchlist stocks approaching earnings or below MA200',
  ],
  '/portfolio': [
    'Review my portfolio concentration, top risks, and upcoming earnings',
    'Set up breaking-news investigation alerts for my top 3 holdings',
  ],
  '/radar': [
    'Interpret today’s market regime and converging signals for my holdings',
    'Which holdings are most exposed to the current macro backdrop?',
  ],
  '/calendar': [
    'Prepare an earnings & macro preview for my holdings this week',
    'Which upcoming calendar events could move my portfolio most?',
  ],
  '/alerts': [
    'List my active monitors and suggest missing downside alerts on my holdings',
    'Create a breaking-news investigation alert for my largest position',
  ],
  '/views': [
    'Summarize my latest Daily Briefing and highlight action items',
    'Build a weekly portfolio health dashboard view with a schedule',
  ],
  '/workflows': [
    'Inspect my scheduled jobs and suggest useful recurring reports',
    'Run my daily market summary workflow now',
  ],
  '/research': [
    'Which holdings do not have an up-to-date research thesis yet?',
    'Compare conviction and key risks across my saved research theses',
  ],
};

function getContextualPrompts(pathname) {
  const key = Object.keys(PAGE_PROMPTS).find((p) => pathname.startsWith(p));
  return PAGE_PROMPTS[key] || [
    'Brief me on my portfolio, alerts, and market regime today',
    'What upcoming earnings or macro catalysts matter for my holdings?',
  ];
}

export default function AgentDrawer() {
  const open = useLayoutStore((s) => s.agentDrawerOpen);
  const toggle = useLayoutStore((s) => s.toggleAgentDrawer);
  const close = useLayoutStore((s) => s.closeAgentDrawer);
  const location = useLocation();
  const navigate = useNavigate();

  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const clearMessages = useChatStore((s) => s.clearMessages);
  const sendMessage = useChatStore((s) => s.sendMessage);

  const isOnDesk = location.pathname === '/';

  useKeyboardShortcuts({
    'mod+j': () => {
      if (isOnDesk) return;
      toggle();
    },
  });

  if (isOnDesk || !open) return null;

  const hasMessages = messages.length > 0 || isStreaming;
  const prompts = getContextualPrompts(location.pathname);

  return (
    <aside
      aria-label="Nirvana Companion Drawer"
      className="w-[440px] max-w-[92vw] shrink-0 h-full border-l border-border/80 bg-surface-1/95 backdrop-blur-xl flex flex-col z-30 shadow-[-16px_0_40px_-16px_rgba(0,0,0,0.6)] animate-in slide-in-from-right duration-150"
    >
      {/* Header */}
      <div className="h-12 px-4 border-b border-border/80 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-6 h-6 rounded-lg bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center shrink-0">
            <Bot className="h-3.5 w-3.5 text-primary" />
          </div>
          <span className="text-xs font-semibold tracking-tight text-foreground truncate">
            Nirvana Companion
          </span>
          {isStreaming && (
            <span className="inline-block w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => clearMessages()}
            className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
            title="New conversation"
            aria-label="New conversation"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              close();
              navigate('/');
            }}
            className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
            title="Expand to Desk"
            aria-label="Expand to Desk"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={close}
            className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
            title="Close drawer (⌘J)"
            aria-label="Close companion drawer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Stream or contextual quick launcher */}
      {hasMessages ? (
        <CanvasStream />
      ) : (
        <div className="flex-1 overflow-y-auto p-5 flex flex-col justify-center gap-4">
          <div className="flex items-center gap-2 text-primary">
            <Sparkles className="h-4 w-4" />
            <span className="text-[11px] font-mono uppercase tracking-[0.08em] font-semibold">
              Contextual Companion
            </span>
          </div>
          <p className="text-xs text-muted-foreground leading-relaxed">
            Ask Nirvana to analyze what you are viewing, schedule a recurring report, or set an autonomous alert — without leaving this screen.
          </p>
          <div className="space-y-2">
            {prompts.map((prompt) => (
              <button
                key={prompt}
                type="button"
                onClick={() => sendMessage(prompt)}
                className="surface-card w-full text-left rounded-xl px-3.5 py-2.5 text-xs text-foreground hover:border-primary/40 hover:bg-accent/60 transition-all"
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>
      )}

      <PendingActionsBar />
      <ComposeBar />
    </aside>
  );
}

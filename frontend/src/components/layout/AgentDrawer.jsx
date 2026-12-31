import { useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Bot, Maximize2, Plus, Sparkles, X, Inbox } from 'lucide-react';
import useLayoutStore from '../../stores/layoutStore';
import useChatStore from '../../stores/chatStore';
import useInboxStore from '../../stores/inboxStore';
import useKeyboardShortcuts from '../../hooks/useKeyboardShortcuts';
import CanvasStream from '../canvas/CanvasStream';
import PendingActionsBar from '../chat/PendingActionsBar';
import ComposeBar from './ComposeBar';

const PAGE_META = [
  {
    prefix: '/watchlists',
    label: 'Watchlists',
    prompts: [
      'Which tickers on my watchlists have the strongest momentum setups?',
      'Flag any watchlist stocks approaching earnings or below MA200',
    ],
  },
  {
    prefix: '/portfolio',
    label: 'Portfolio',
    prompts: [
      'Review my portfolio concentration, top risks, and upcoming earnings',
      'Set up breaking-news investigation alerts for my top 3 holdings',
    ],
  },
  {
    prefix: '/radar',
    label: 'Market Radar',
    prompts: [
      'Interpret today’s market regime and converging signals for my holdings',
      'Which holdings are most exposed to the current macro backdrop?',
    ],
  },
  {
    prefix: '/calendar',
    label: 'Calendar',
    prompts: [
      'Prepare an earnings & macro preview for my holdings this week',
      'Which upcoming calendar events could move my portfolio most?',
    ],
  },
  {
    prefix: '/alerts',
    label: 'Alerts',
    prompts: [
      'List my active monitors and suggest missing downside alerts on my holdings',
      'Create a breaking-news investigation alert for my largest position',
    ],
  },
  {
    prefix: '/views',
    label: 'Views',
    prompts: [
      'Summarize my latest Daily Briefing and highlight action items',
      'Build a weekly portfolio health dashboard view with a schedule',
    ],
  },
  {
    prefix: '/workflows',
    label: 'Workflows',
    prompts: [
      'Inspect my scheduled jobs and suggest useful recurring reports',
      'Run my daily market summary workflow now',
    ],
  },
  {
    prefix: '/research',
    label: 'Research',
    prompts: [
      'Which holdings do not have an up-to-date research thesis yet?',
      'Compare conviction and key risks across my saved research theses',
    ],
  },
  {
    prefix: '/logs',
    label: 'Logs',
    prompts: [
      'Review recent agent runs and highlight any recurring tool errors or slow steps',
      'Summarize my LLM token usage and cost drivers this week',
    ],
  },
];

const DEFAULT_META = {
  label: 'Workspace',
  prompts: [
    'Brief me on my portfolio, alerts, and market regime today',
    'What upcoming earnings or macro catalysts matter for my holdings?',
  ],
};

function getPageMeta(pathname) {
  return PAGE_META.find((p) => pathname.startsWith(p.prefix)) || DEFAULT_META;
}

export default function AgentDrawer() {
  const open = useLayoutStore((s) => s.agentDrawerOpen);
  const toggle = useLayoutStore((s) => s.toggleAgentDrawer);
  const close = useLayoutStore((s) => s.closeAgentDrawer);
  const setHandoffReturn = useLayoutStore((s) => s.setHandoffReturn);
  const showDesk = useLayoutStore((s) => s.showDesk);
  const showThread = useLayoutStore((s) => s.showThread);
  const location = useLocation();
  const navigate = useNavigate();

  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const currentConversationId = useChatStore((s) => s.currentConversationId);
  const conversations = useChatStore((s) => s.conversations);
  const clearMessages = useChatStore((s) => s.clearMessages);
  const sendMessage = useChatStore((s) => s.sendMessage);
  const unreadCount = useInboxStore((s) => s.pulse?.unread_count || 0);

  const isOnDesk = location.pathname === '/';
  const pageMeta = getPageMeta(location.pathname);
  const currentConv = conversations.find((c) => c.id === currentConversationId);

  const handleHandoffToDesk = useCallback(() => {
    setHandoffReturn(location.pathname + location.search, pageMeta.label);
    if (messages.length > 0 || isStreaming) {
      showThread();
    } else {
      showDesk();
    }
    close();
    navigate('/');
  }, [setHandoffReturn, location.pathname, location.search, pageMeta.label, messages.length, isStreaming, showThread, showDesk, close, navigate]);

  useKeyboardShortcuts({
    'mod+j': () => {
      if (isOnDesk) return;
      toggle();
    },
    'mod+shift+j': () => {
      if (isOnDesk || !open) return;
      handleHandoffToDesk();
    },
  });

  if (isOnDesk || !open) return null;

  const hasMessages = messages.length > 0 || isStreaming;

  return (
    <aside
      aria-label="Nirvana Companion Drawer"
      className="w-[460px] max-w-[92vw] shrink-0 h-full border-l border-border/80 bg-surface-1/95 backdrop-blur-xl flex flex-col z-30 shadow-[-16px_0_40px_-16px_rgba(0,0,0,0.6)] animate-in slide-in-from-right duration-150"
    >
      {/* Header */}
      <div className="h-12 px-3.5 border-b border-border/80 flex items-center justify-between gap-2 shrink-0 bg-surface-1/90">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-6 h-6 rounded-lg bg-primary/15 ring-1 ring-inset ring-primary/30 flex items-center justify-center shrink-0">
            <Bot className="h-3.5 w-3.5 text-primary" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-semibold tracking-tight text-foreground truncate">
                {currentConv?.title || currentConv?.short_name || 'Nirvana Companion'}
              </span>
              {isStreaming && (
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-primary animate-pulse shrink-0" />
              )}
            </div>
            <div className="flex items-center gap-1.5 text-[10px] font-mono text-muted-foreground">
              <span className="uppercase tracking-[0.06em] text-primary/90">
                {pageMeta.label}
              </span>
              {hasMessages && (
                <>
                  <span>·</span>
                  <span>Live thread</span>
                </>
              )}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {unreadCount > 0 && !hasMessages && (
            <button
              type="button"
              onClick={handleHandoffToDesk}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-primary/15 text-primary ring-1 ring-inset ring-primary/30 text-[10.5px] font-mono font-semibold hover:bg-primary/25 transition-colors"
              title="Open Companion Inbox on Desk"
            >
              <Inbox className="h-3 w-3" />
              {unreadCount}
            </button>
          )}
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
            onClick={handleHandoffToDesk}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-secondary/90 hover:bg-primary/15 text-foreground hover:text-primary border border-border/80 hover:border-primary/35 text-[11px] font-medium transition-all active:scale-[0.98]"
            title="Continue this thread on the full Desk (⌘⇧J)"
            aria-label="Expand to Desk"
          >
            <Maximize2 className="h-3 w-3" />
            <span>Desk</span>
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
            <span className="text-[10.5px] font-mono uppercase tracking-[0.08em] font-semibold">
              Contextual Companion · {pageMeta.label}
            </span>
          </div>
          <p className="text-xs text-muted-foreground leading-relaxed">
            Ask Nirvana to analyze what you are viewing, schedule a recurring report, or set an autonomous alert — or hit{' '}
            <kbd className="font-mono text-[10px] bg-card px-1.5 py-0.5 rounded border border-border/80 text-foreground">
              ⌘⇧J
            </kbd>{' '}
            to expand into the full Desk.
          </p>
          <div className="space-y-2">
            {pageMeta.prompts.map((prompt) => (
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
      <ComposeBar compact />
    </aside>
  );
}

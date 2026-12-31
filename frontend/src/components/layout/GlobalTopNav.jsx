import { Link, useLocation } from 'react-router-dom';
import {
  Bot,
  Briefcase,
  Layers,
  Radar,
  Sun,
  Moon,
  Search,
  Sparkles,
} from 'lucide-react';
import { selectedClasses } from '../../lib/selectedState';
import useThemeStore from '../../stores/themeStore';
import useLayoutStore from '../../stores/layoutStore';
import useInboxStore from '../../stores/inboxStore';
import useChatStore from '../../stores/chatStore';

const PILLARS = [
  {
    id: 'desk',
    label: 'Desk',
    path: '/',
    icon: Bot,
    match: (p) => p === '/',
  },
  {
    id: 'investments',
    label: 'Investments',
    path: '/watchlists',
    icon: Briefcase,
    match: (p) => p.startsWith('/watchlists') || p.startsWith('/portfolio'),
  },
  {
    id: 'ops',
    label: 'Operations',
    path: '/views',
    icon: Layers,
    match: (p) =>
      p.startsWith('/views') ||
      p.startsWith('/research') ||
      p.startsWith('/alerts') ||
      p.startsWith('/workflows'),
  },
  {
    id: 'markets',
    label: 'Markets',
    path: '/radar',
    icon: Radar,
    match: (p) => p.startsWith('/radar') || p.startsWith('/calendar'),
  },
];

function navItemClasses(active) {
  const base = `relative group inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium transition-all duration-fast
    text-muted-foreground hover:text-foreground hover:bg-accent/70 focus-visible:outline-none focus-visible:ring-2
    focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background`;
  return `${base} ${active ? `${selectedClasses} font-semibold` : ''}`;
}

export default function GlobalTopNav() {
  const { pathname } = useLocation();
  const mode = useThemeStore((s) => s.mode);
  const setMode = useThemeStore((s) => s.setMode);
  const agentDrawerOpen = useLayoutStore((s) => s.agentDrawerOpen);
  const toggleAgentDrawer = useLayoutStore((s) => s.toggleAgentDrawer);
  const showDesk = useLayoutStore((s) => s.showDesk);
  const pulse = useInboxStore((s) => s.pulse);
  const isStreaming = useChatStore((s) => s.isStreaming);

  const isDark =
    mode === 'dark' ||
    (mode === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches);

  const toggleTheme = () => setMode(isDark ? 'light' : 'dark');

  const openCommandPalette = () => {
    window.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'k', metaKey: true, ctrlKey: true, bubbles: true }),
    );
  };

  const attentionCount = (pulse?.unread_count || 0) + (pulse?.pending_actions_count || 0);
  const isOnDesk = pathname === '/';

  return (
    <header className="glass-bar flex items-center justify-between gap-3 h-12 px-4 border-b border-border/80 shrink-0 z-20">
      <nav aria-label="Primary navigation" className="flex items-center gap-1 py-1">
        {PILLARS.map(({ id, label, path, icon: Icon, match }) => {
          const active = match(pathname);
          return (
            <Link
              key={id}
              to={path}
              onClick={id === 'desk' ? showDesk : undefined}
              className={navItemClasses(active)}
            >
              <Icon
                className={`h-3.5 w-3.5 shrink-0 transition-colors ${
                  active
                    ? 'text-primary'
                    : 'text-muted-foreground/75 group-hover:text-foreground'
                }`}
                strokeWidth={active ? 2.2 : 1.75}
              />
              <span className="whitespace-nowrap">{label}</span>
              {id === 'desk' && attentionCount > 0 && (
                <span
                  data-testid="desk-attention-badge"
                  className="ml-0.5 inline-flex items-center justify-center min-w-[16px] h-4 px-1 rounded-full bg-primary text-primary-foreground font-mono text-[10px] font-bold tabular-nums"
                >
                  {attentionCount}
                </span>
              )}
              {active && (
                <span className="absolute -bottom-[7px] left-2.5 right-2.5 h-[2px] rounded-full bg-primary shadow-[0_0_8px_hsl(var(--primary)/0.75)]" />
              )}
            </Link>
          );
        })}
      </nav>

      {/* Right-side Quick Controls */}
      <div className="flex items-center gap-1.5 shrink-0">
        {!isOnDesk && (
          <button
            type="button"
            onClick={toggleAgentDrawer}
            className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-lg border text-[11.5px] font-medium transition-all duration-fast ${
              agentDrawerOpen
                ? `${selectedClasses} border-transparent`
                : 'border-border/80 bg-card/70 text-foreground hover:border-input hover:bg-accent'
            }`}
            title="Toggle Companion Drawer (⌘J)"
          >
            <Sparkles className="h-3 w-3 text-primary" />
            <span>Ask AI</span>
            {isStreaming && (
              <span className="w-1.5 h-1.5 rounded-full bg-primary animate-pulse" />
            )}
            <kbd className="font-mono text-[10px] text-muted-foreground bg-muted/70 px-1 py-0.25 rounded">
              ⌘J
            </kbd>
          </button>
        )}

        <button
          type="button"
          onClick={openCommandPalette}
          className="hidden sm:inline-flex items-center gap-2 h-7 px-2.5 rounded-lg border border-border/80 bg-card/70 text-[11.5px] text-muted-foreground hover:text-foreground hover:border-input hover:bg-accent transition-all duration-fast"
          title="Command Palette (⌘K)"
        >
          <Search className="h-3 w-3" />
          <span className="hidden md:inline">Jump</span>
          <kbd className="font-mono text-[10px] text-muted-foreground/80 bg-muted/70 px-1 py-0.25 rounded">
            ⌘K
          </kbd>
        </button>

        <button
          type="button"
          onClick={toggleTheme}
          className="inline-flex items-center justify-center h-7 w-7 rounded-lg border border-border/80 bg-card/70 text-muted-foreground hover:text-foreground hover:border-input hover:bg-accent transition-all duration-fast"
          title={isDark ? 'Switch to Light mode' : 'Switch to Obsidian Dark mode'}
          aria-label="Toggle color theme"
        >
          {isDark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
        </button>
      </div>
    </header>
  );
}

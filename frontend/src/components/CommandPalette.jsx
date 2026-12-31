import { useState, useEffect, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import useChatStore from '../stores/chatStore';
import useCanvasStore from '../stores/canvasStore';
import useLayoutStore from '../stores/layoutStore';
import useKeyboardShortcuts from '../hooks/useKeyboardShortcuts';
import {
  Search,
  MessageSquare,
  BarChart3,
  Briefcase,
  Compass,
  PieChart,
  Settings,
  Plus,
  StickyNote,
  Bot,
  ScrollText,
  TrendingUp,
  Radar,
  CalendarDays,
  Bell,
  BookOpen,
  LayoutDashboard,
  CalendarClock,
} from 'lucide-react';

const STATIC_ACTIONS = [
  { id: 'new-analysis', label: 'New Thread', icon: Plus, category: 'Actions' },
  { id: 'add-note', label: 'Add Note to Thread', icon: StickyNote, category: 'Actions' },
  { id: 'nav-agent', label: 'Go to Desk', icon: Bot, category: 'Navigate', path: '/' },
  { id: 'nav-watchlists', label: 'Go to Watchlists', icon: BarChart3, category: 'Navigate', path: '/watchlists' },
  { id: 'nav-portfolio', label: 'Go to Portfolio', icon: Briefcase, category: 'Navigate', path: '/portfolio' },
  { id: 'nav-radar', label: 'Go to Market Radar', icon: Radar, category: 'Navigate', path: '/radar' },
  { id: 'nav-calendar', label: 'Go to Calendar', icon: CalendarDays, category: 'Navigate', path: '/calendar' },
  { id: 'nav-alerts', label: 'Go to Alerts', icon: Bell, category: 'Navigate', path: '/alerts' },
  { id: 'nav-views', label: 'Go to Views', icon: LayoutDashboard, category: 'Navigate', path: '/views' },
  { id: 'nav-workflows', label: 'Go to Workflows', icon: CalendarClock, category: 'Navigate', path: '/workflows' },
  { id: 'nav-research', label: 'Go to Research', icon: BookOpen, category: 'Navigate', path: '/research' },
  { id: 'nav-logs', label: 'Go to Agent Logs', icon: ScrollText, category: 'Navigate', path: '/logs' },
  { id: 'nav-settings', label: 'Go to Settings', icon: Settings, category: 'Navigate', path: '/settings' },
];

const QUICK_PROMPTS = [
  { id: 'prompt-scan', label: 'Scan my watchlist for opportunities', icon: MessageSquare, category: 'Quick Prompts' },
  { id: 'prompt-portfolio', label: 'Review my portfolio risk and upcoming earnings', icon: MessageSquare, category: 'Quick Prompts' },
  { id: 'prompt-aapl', label: 'Deep-dive AAPL valuation', icon: MessageSquare, category: 'Quick Prompts' },
];

export default function CommandPalette() {
  const open = useLayoutStore((s) => s.commandPaletteOpen);
  const openPalette = useLayoutStore((s) => s.openCommandPalette);
  const closePalette = useLayoutStore((s) => s.closeCommandPalette);
  const showDesk = useLayoutStore((s) => s.showDesk);
  const showThread = useLayoutStore((s) => s.showThread);
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef(null);
  const navigate = useNavigate();
  const { createConversation, sendMessage, clearMessages, isStreaming } = useChatStore();
  const { addNote } = useCanvasStore();

  const closeAndReset = () => {
    setQuery('');
    setSelectedIndex(0);
    closePalette();
  };

  useKeyboardShortcuts({
    'mod+k': () => {
      setQuery('');
      setSelectedIndex(0);
      openPalette();
    },
  });

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => inputRef.current?.focus(), 50);
    return () => clearTimeout(t);
  }, [open]);

  const allActions = useMemo(() => [...STATIC_ACTIONS, ...QUICK_PROMPTS], []);

  const filtered = useMemo(() => {
    if (!query.trim()) return allActions;
    const q = query.toLowerCase();
    return allActions.filter((a) => a.label.toLowerCase().includes(q));
  }, [query, allActions]);

  const grouped = useMemo(() => {
    const groups = {};
    filtered.forEach((a) => {
      if (!groups[a.category]) groups[a.category] = [];
      groups[a.category].push(a);
    });
    return groups;
  }, [filtered]);

  const flatFiltered = filtered;

  const flatIndexMap = useMemo(() => {
    const map = {};
    flatFiltered.forEach((a, i) => { map[a.id] = i; });
    return map;
  }, [flatFiltered]);

  const executeAction = async (action) => {
    closeAndReset();
    if (action.path) {
      if (action.path === '/') showDesk();
      navigate(action.path);
      return;
    }
    switch (action.id) {
      case 'new-analysis':
        await createConversation();
        navigate('/');
        break;
      case 'add-note':
        addNote();
        showThread();
        navigate('/');
        break;
      default:
        if (action.id.startsWith('prompt-')) {
          if (!isStreaming) clearMessages();
          navigate('/');
          await sendMessage(action.label);
        }
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Escape') {
      closeAndReset();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIndex((i) => Math.min(i + 1, flatFiltered.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && flatFiltered[selectedIndex]) {
      e.preventDefault();
      executeAction(flatFiltered[selectedIndex]);
    }
  };

  if (!open) return null;

  return (
    <>
      <div
        className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-md animate-in fade-in duration-150"
        onClick={closeAndReset}
      />

      <div className="fixed inset-0 z-[101] flex items-start justify-center pt-[16vh] px-4 pointer-events-none">
        <div className="pointer-events-auto w-full max-w-lg bg-popover/95 backdrop-blur-xl border border-border rounded-2xl shadow-[0_24px_64px_-16px_rgba(0,0,0,0.65),inset_0_1px_0_0_hsl(var(--specular)/0.08)] overflow-hidden animate-in fade-in zoom-in-95 duration-150">
          {/* Search input */}
          <div className="flex items-center gap-3 px-4 py-3.5 border-b border-border/80">
            <Search className="h-4 w-4 text-primary shrink-0" />
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setSelectedIndex(0);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Jump to a page, run an action, or prompt Nirvana…"
              className="flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground/75 outline-none"
            />
            <kbd className="font-mono text-[10px] text-muted-foreground bg-muted px-1.5 py-0.5 rounded border border-border/70">
              ESC
            </kbd>
          </div>

          {/* Results */}
          <div className="max-h-80 overflow-y-auto py-1.5">
            {flatFiltered.length === 0 && (
              <p className="text-xs text-muted-foreground text-center py-8">No matching commands</p>
            )}

            {Object.entries(grouped).map(([category, items]) => (
              <div key={category} className="mb-1">
                <div className="px-4 py-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground/70">
                  {category}
                </div>
                {items.map((action) => {
                  const idx = flatIndexMap[action.id];
                  const Icon = action.icon;
                  const isSelected = idx === selectedIndex;
                  return (
                    <button
                      key={action.id}
                      onClick={() => executeAction(action)}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex items-center gap-3 w-full px-4 py-2 text-[13px] text-left transition-colors duration-fast ${
                        isSelected
                          ? 'bg-primary/10 text-primary font-medium'
                          : 'text-foreground/90 hover:bg-accent/60'
                      }`}
                    >
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          isSelected ? 'text-primary' : 'text-muted-foreground'
                        }`}
                      />
                      <span className="flex-1 truncate">{action.label}</span>
                      {isSelected && (
                        <kbd className="font-mono text-[10px] text-primary/80">↵</kbd>
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>

          {/* Footer */}
          <div className="flex items-center gap-4 px-4 py-2 border-t border-border/70 bg-surface/50 text-[10.5px] font-mono text-muted-foreground/75">
            <span>↑↓ navigate</span>
            <span>↵ execute</span>
            <span>esc close</span>
          </div>
        </div>
      </div>
    </>
  );
}

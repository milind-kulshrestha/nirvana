import { useEffect, useMemo, useState, useRef } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import useLayoutStore from '../../stores/layoutStore';
import useAuthStore from '../../stores/authStore';
import useChatStore from '../../stores/chatStore';
import useFilesStore from '../../stores/filesStore';
import usePinsStore from '../../stores/pinsStore';
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from '../ui/context-menu';
import {
  Plus,
  Search,
  Pin,
  PinOff,
  MessageSquare,
  BarChart3,
  Briefcase,
  PieChart,
  Compass,
  Bot,
  Sparkles,
  FileText,
  Server,
  ChevronDown,
  ChevronRight,
  Settings as SettingsIcon,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react';

const DASHBOARDS = [
  { label: 'Watchlists', path: '/watchlists', icon: BarChart3 },
  { label: 'Portfolio', path: '/portfolio', icon: Briefcase },
  { label: 'ETF', path: '/etf', icon: PieChart },
  { label: 'Discover', path: '/discover', icon: Compass },
];

const FILE_FOLDERS = [
  { kind: 'agents', label: 'Agents', icon: Bot },
  { kind: 'skills', label: 'Skills', icon: Sparkles },
  { kind: 'custom-instructions', label: 'Instructions', icon: FileText },
  { kind: 'mcp-servers', label: 'MCP Servers', icon: Server },
];

const FOLDER_ICON_BY_KIND = Object.fromEntries(
  FILE_FOLDERS.map((f) => [f.kind, f.icon]),
);

const RECENTS_LIMIT = 10;

function SectionHeader({ label, action }) {
  return (
    <div className="flex items-center justify-between px-3 pt-3 pb-1">
      <span className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground/60">
        {label}
      </span>
      {action}
    </div>
  );
}

function NavRow({ icon: Icon, label, active, onClick, to, collapsed, indent = false, title }) {
  const className = `
    flex items-center gap-3 ${indent ? 'pl-7 pr-3' : 'px-3'} py-1.5 rounded-md text-sm w-full text-left
    transition-colors duration-fast
    ${active
      ? 'bg-primary/10 text-primary font-medium'
      : 'text-muted-foreground hover:text-foreground hover:bg-muted'
    }
    ${collapsed ? 'justify-center px-2' : ''}
  `;
  const content = (
    <>
      {Icon && (
        <Icon
          className="h-[16px] w-[16px] shrink-0"
          strokeWidth={active ? 2.25 : 1.75}
        />
      )}
      {!collapsed && (
        <span className="truncate">{label}</span>
      )}
    </>
  );
  if (to) {
    return (
      <Link to={to} className={className} title={collapsed ? (title || label) : undefined}>
        {content}
      </Link>
    );
  }
  return (
    <button onClick={onClick} className={className} title={collapsed ? (title || label) : undefined}>
      {content}
    </button>
  );
}

// Wraps a row in a right-click context menu with Pin / Unpin.
function PinMenu({ isPinned, onPin, onUnpin, children }) {
  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>
        <div>{children}</div>
      </ContextMenuTrigger>
      <ContextMenuContent>
        {isPinned ? (
          <ContextMenuItem onSelect={onUnpin}>
            <PinOff className="h-4 w-4" strokeWidth={1.75} />
            Unpin
          </ContextMenuItem>
        ) : (
          <ContextMenuItem onSelect={onPin}>
            <Pin className="h-4 w-4" strokeWidth={1.75} />
            Pin
          </ContextMenuItem>
        )}
      </ContextMenuContent>
    </ContextMenu>
  );
}

function FileRow({ kind, item, collapsed }) {
  const isPinned = usePinsStore((s) => s.isFilePinned(kind, item.slug));
  const pinFile = usePinsStore((s) => s.pinFile);
  const unpinFile = usePinsStore((s) => s.unpinFile);

  if (collapsed) return null;

  return (
    <PinMenu
      isPinned={isPinned}
      onPin={() => pinFile(kind, item.slug)}
      onUnpin={() => unpinFile(kind, item.slug)}
    >
      <div
        className="pl-9 pr-3 py-1 text-sm text-muted-foreground/80 truncate cursor-default"
        title={item.description || item.slug}
      >
        {item.name || item.slug}
      </div>
    </PinMenu>
  );
}

function FileFolder({ kind, label, icon, expanded, onToggle, collapsed }) {
  const items = useFilesStore((s) => s[kind]);
  const Icon = icon;
  return (
    <div>
      <button
        onClick={onToggle}
        className={`
          flex items-center ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'} py-1.5 rounded-md text-sm w-full text-left
          text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast
        `}
        title={collapsed ? label : undefined}
      >
        {!collapsed && (
          expanded
            ? <ChevronDown className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            : <ChevronRight className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
        )}
        <Icon className="h-[16px] w-[16px] shrink-0" strokeWidth={1.75} />
        {!collapsed && (
          <>
            <span className="flex-1 truncate">{label}</span>
            {items.length > 0 && (
              <span className="text-[10px] text-muted-foreground/60 tabular-nums">
                {items.length}
              </span>
            )}
          </>
        )}
      </button>
      {!collapsed && expanded && (
        <div className="mt-0.5 space-y-px">
          {items.length === 0 && (
            <div className="pl-9 pr-3 py-1 text-xs text-muted-foreground/50 italic">
              none yet
            </div>
          )}
          {items.map((item) => (
            <FileRow key={item.slug} kind={kind} item={item} collapsed={collapsed} />
          ))}
        </div>
      )}
    </div>
  );
}

function ThreadRow({ conversation, active, onSelect, collapsed }) {
  const isPinned = usePinsStore((s) => s.isThreadPinned(conversation.id));
  const pinThread = usePinsStore((s) => s.pinThread);
  const unpinThread = usePinsStore((s) => s.unpinThread);

  return (
    <PinMenu
      isPinned={isPinned}
      onPin={() => pinThread(conversation.id)}
      onUnpin={() => unpinThread(conversation.id)}
    >
      <NavRow
        icon={MessageSquare}
        label={conversation.title || 'Untitled'}
        active={active}
        onClick={onSelect}
        collapsed={collapsed}
        title={conversation.title || 'Untitled'}
      />
    </PinMenu>
  );
}

function UserPopover({ collapsed }) {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return;
    const handler = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [open]);

  const initials = (user?.email || '?').slice(0, 1).toUpperCase();
  const display = user?.email || 'Signed in';

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className={`
          flex items-center ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'} py-2 rounded-md text-sm w-full text-left
          text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast
        `}
        title={collapsed ? display : undefined}
      >
        <span className="flex items-center justify-center w-7 h-7 rounded-full bg-primary/15 text-primary text-xs font-semibold shrink-0">
          {initials}
        </span>
        {!collapsed && (
          <span className="flex-1 truncate text-foreground">{display}</span>
        )}
      </button>
      {open && (
        <div className={`
          absolute bottom-full mb-1 z-20 bg-popover border border-border rounded-lg shadow-lg overflow-hidden
          ${collapsed ? 'left-full ml-2 bottom-0 w-44' : 'left-2 right-2'}
        `}>
          <button
            onClick={() => { setOpen(false); navigate('/settings'); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <SettingsIcon className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Settings
          </button>
          <button
            onClick={() => { setOpen(false); logout(); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <LogOut className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export default function LeftSidebar() {
  const sidebarCollapsed = useLayoutStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useLayoutStore((s) => s.toggleSidebar);
  const openCommandPalette = useLayoutStore((s) => s.openCommandPalette);

  const location = useLocation();
  const navigate = useNavigate();

  const conversations = useChatStore((s) => s.conversations);
  const currentConversationId = useChatStore((s) => s.currentConversationId);
  const loadConversations = useChatStore((s) => s.loadConversations);
  const selectConversation = useChatStore((s) => s.selectConversation);
  const clearMessages = useChatStore((s) => s.clearMessages);

  const loadAllFiles = useFilesStore((s) => s.loadAll);
  const filesAgents = useFilesStore((s) => s.agents);
  const filesSkills = useFilesStore((s) => s.skills);
  const filesInstructions = useFilesStore((s) => s['custom-instructions']);
  const filesMcpServers = useFilesStore((s) => s['mcp-servers']);
  const allFiles = useMemo(
    () => ({
      agents: filesAgents,
      skills: filesSkills,
      'custom-instructions': filesInstructions,
      'mcp-servers': filesMcpServers,
    }),
    [filesAgents, filesSkills, filesInstructions, filesMcpServers],
  );

  const pinnedThreadIds = usePinsStore((s) => s.threadIds);
  const pinnedFiles = usePinsStore((s) => s.files);

  // Folder expand/collapse — local to session.
  const [foldersExpanded, setFoldersExpanded] = useState({
    agents: false,
    skills: false,
    'custom-instructions': false,
    'mcp-servers': false,
  });

  useEffect(() => {
    loadConversations();
    loadAllFiles();
  }, [loadConversations, loadAllFiles]);

  const newChat = () => {
    clearMessages();
    navigate('/');
  };

  const handleSelectConversation = (id) => {
    selectConversation(id);
    navigate('/');
  };

  const isDashboardActive = (path) => location.pathname.startsWith(path);

  const recents = conversations.slice(0, RECENTS_LIMIT);

  // Resolve pinned references against current state; silently drop stale ones.
  const pinnedThreads = useMemo(
    () =>
      pinnedThreadIds
        .map((id) => conversations.find((c) => c.id === id))
        .filter(Boolean),
    [pinnedThreadIds, conversations],
  );
  const resolvedPinnedFiles = useMemo(
    () =>
      pinnedFiles
        .map(({ kind, slug }) => {
          const file = allFiles[kind]?.find((f) => f.slug === slug);
          return file ? { kind, file } : null;
        })
        .filter(Boolean),
    [pinnedFiles, allFiles],
  );
  const hasPinned = pinnedThreads.length + resolvedPinnedFiles.length > 0;

  return (
    <aside
      className={`
        flex flex-col h-full bg-card border-r border-border shrink-0 transition-all duration-normal
        ${sidebarCollapsed ? 'w-16' : 'w-64'}
      `}
    >
      {/* Header: logo + collapse */}
      <div className={`flex items-center h-14 border-b border-border shrink-0 ${sidebarCollapsed ? 'justify-center px-2' : 'px-4'}`}>
        {!sidebarCollapsed && (
          <span className="flex-1 text-base font-bold tracking-tight text-foreground">
            Nirvana
          </span>
        )}
        {sidebarCollapsed && (
          <span className="text-base font-bold text-primary">N</span>
        )}
        {!sidebarCollapsed && (
          <button
            onClick={toggleSidebar}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast"
            title="Collapse sidebar"
          >
            <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} />
          </button>
        )}
      </div>

      {/* Scrollable nav */}
      <nav className="flex-1 overflow-y-auto px-2 py-2 space-y-0.5">
        {/* New chat / Search */}
        <NavRow
          icon={Plus}
          label="New chat"
          onClick={newChat}
          collapsed={sidebarCollapsed}
        />
        <NavRow
          icon={Search}
          label="Search"
          onClick={openCommandPalette}
          collapsed={sidebarCollapsed}
          title="Search (⌘K)"
        />

        {sidebarCollapsed && <div className="my-2 mx-3 border-t border-border" />}

        {/* Pinned */}
        {!sidebarCollapsed && <SectionHeader label="Pinned" />}
        {!sidebarCollapsed && !hasPinned && (
          <div className="px-3 pb-1 text-xs text-muted-foreground/50 italic">
            <Pin className="inline h-3 w-3 mr-1 -mt-0.5" strokeWidth={1.75} />
            Right-click a thread or file to pin
          </div>
        )}
        {!sidebarCollapsed && pinnedThreads.map((c) => (
          <ThreadRow
            key={`pin-thread-${c.id}`}
            conversation={c}
            active={currentConversationId === c.id && location.pathname === '/'}
            onSelect={() => handleSelectConversation(c.id)}
            collapsed={sidebarCollapsed}
          />
        ))}
        {!sidebarCollapsed && resolvedPinnedFiles.map(({ kind, file }) => {
          const Icon = FOLDER_ICON_BY_KIND[kind];
          return (
            <PinMenu
              key={`pin-file-${kind}-${file.slug}`}
              isPinned
              onUnpin={() => usePinsStore.getState().unpinFile(kind, file.slug)}
              onPin={() => {}}
            >
              <div
                className="flex items-center gap-3 px-3 py-1.5 rounded-md text-sm text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast cursor-default"
                title={file.description || file.slug}
              >
                {Icon && <Icon className="h-[16px] w-[16px] shrink-0" strokeWidth={1.75} />}
                <span className="truncate">{file.name || file.slug}</span>
              </div>
            </PinMenu>
          );
        })}

        {/* Recents */}
        {!sidebarCollapsed && <SectionHeader label="Recents" />}
        {recents.length === 0 && !sidebarCollapsed && (
          <div className="px-3 pb-1 text-xs text-muted-foreground/50 italic">
            No conversations yet
          </div>
        )}
        {recents.map((c) => (
          <ThreadRow
            key={c.id}
            conversation={c}
            active={currentConversationId === c.id && location.pathname === '/'}
            onSelect={() => handleSelectConversation(c.id)}
            collapsed={sidebarCollapsed}
          />
        ))}
        {!sidebarCollapsed && conversations.length > RECENTS_LIMIT && (
          <button
            onClick={openCommandPalette}
            className="flex items-center px-3 py-1 text-xs text-primary hover:underline w-full text-left"
          >
            View all →
          </button>
        )}

        {sidebarCollapsed && <div className="my-2 mx-3 border-t border-border" />}

        {/* Dashboards */}
        {!sidebarCollapsed && <SectionHeader label="Dashboards" />}
        {DASHBOARDS.map((d) => (
          <NavRow
            key={d.path}
            icon={d.icon}
            label={d.label}
            to={d.path}
            active={isDashboardActive(d.path)}
            collapsed={sidebarCollapsed}
          />
        ))}

        {sidebarCollapsed && <div className="my-2 mx-3 border-t border-border" />}

        {/* File folders */}
        {!sidebarCollapsed && <SectionHeader label="Library" />}
        {FILE_FOLDERS.map((f) => (
          <FileFolder
            key={f.kind}
            kind={f.kind}
            label={f.label}
            icon={f.icon}
            expanded={foldersExpanded[f.kind]}
            onToggle={() =>
              setFoldersExpanded((s) => ({ ...s, [f.kind]: !s[f.kind] }))
            }
            collapsed={sidebarCollapsed}
          />
        ))}
      </nav>

      {/* Bottom: user popover + collapse-when-collapsed */}
      <div className="border-t border-border px-2 py-2 space-y-0.5">
        <UserPopover collapsed={sidebarCollapsed} />
        {sidebarCollapsed && (
          <button
            onClick={toggleSidebar}
            className="flex items-center justify-center px-2 py-2 rounded-md w-full text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast"
            title="Expand sidebar"
          >
            <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} />
          </button>
        )}
      </div>
    </aside>
  );
}

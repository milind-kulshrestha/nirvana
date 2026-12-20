import { useEffect, useMemo, useState, useRef, useCallback } from 'react';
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
  ContextMenuSeparator,
  ContextMenuTrigger,
} from '../ui/context-menu';
import SlugDialog from '../workspace/SlugDialog';
import ConfirmDialog from '../workspace/ConfirmDialog';
import {
  Plus,
  Search as SearchIcon,
  Pin,
  PinOff,
  Pencil,
  Copy,
  Trash2,
  MessageSquare,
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
  BookOpen,
  LayoutDashboard,
  History as HistoryIcon,
} from 'lucide-react';
import { API_BASE } from '../../config';
import {
  GROUP_KEYS,
  GROUP_LABELS,
  COLLAPSED_GROUP_LIMIT,
  classifyTimestamp,
  formatRelativeTime,
  extractTicker,
  buildPreviewSnippet,
} from './sidebarUtils';

const FILE_FOLDERS = [
  { kind: 'agents', label: 'Agents', icon: Bot },
  { kind: 'skills', label: 'Skills', icon: Sparkles },
  { kind: 'custom-instructions', label: 'Instructions', icon: FileText },
  { kind: 'mcp-servers', label: 'MCP Servers', icon: Server },
  { kind: 'research', label: 'Research', icon: BookOpen },
  { kind: 'views', label: 'Views', icon: LayoutDashboard },
];

const FOLDER_ICON_BY_KIND = Object.fromEntries(
  FILE_FOLDERS.map((f) => [f.kind, f.icon]),
);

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

function NavRow({ icon: Icon, label, description, active, onClick, to, collapsed, indent = false, title }) {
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
        <span className="flex-1 min-w-0 truncate">{label}</span>
      )}
      {!collapsed && description && (
        <span className="text-[11px] text-muted-foreground/60 tabular-nums shrink-0">
          {description}
        </span>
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

// File-row context menu adds CRUD on top of the pin/unpin gesture.
function FileMenu({ kind, slug, isPinned, onPin, onUnpin, onRename, onDuplicate, onDelete, children }) {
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
        <ContextMenuSeparator />
        <ContextMenuItem onSelect={() => onRename(kind, slug)}>
          <Pencil className="h-4 w-4" strokeWidth={1.75} />
          Rename
        </ContextMenuItem>
        <ContextMenuItem onSelect={() => onDuplicate(kind, slug)}>
          <Copy className="h-4 w-4" strokeWidth={1.75} />
          Duplicate
        </ContextMenuItem>
        <ContextMenuSeparator />
        <ContextMenuItem
          onSelect={() => onDelete(kind, slug)}
          className="text-destructive focus:text-destructive"
        >
          <Trash2 className="h-4 w-4" strokeWidth={1.75} />
          Delete
        </ContextMenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}

export function FileRow({ kind, item, collapsed, onRename, onDuplicate, onDelete }) {
  const isPinned = usePinsStore((s) => s.isFilePinned(kind, item.slug));
  const pinFile = usePinsStore((s) => s.pinFile);
  const unpinFile = usePinsStore((s) => s.unpinFile);
  const navigate = useNavigate();
  const location = useLocation();

  if (collapsed) return null;

  const target = `/files/${kind}/${item.slug}`;
  const active = location.pathname === target;

  return (
    <FileMenu
      kind={kind}
      slug={item.slug}
      isPinned={isPinned}
      onPin={() => pinFile(kind, item.slug)}
      onUnpin={() => unpinFile(kind, item.slug)}
      onRename={onRename}
      onDuplicate={onDuplicate}
      onDelete={onDelete}
    >
      <button
        onClick={() => navigate(target)}
        className={`
          pl-9 pr-3 py-1 text-sm w-full text-left truncate rounded-md transition-colors duration-fast
          ${active
            ? 'bg-primary/10 text-primary font-medium'
            : 'text-muted-foreground/80 hover:text-foreground hover:bg-muted'
          }
        `}
        title={item.description || item.slug}
      >
        {item.name || item.slug}
      </button>
    </FileMenu>
  );
}

function FileFolder({
  kind, label, icon, expanded, onToggle, collapsed,
  onNew, onRename, onDuplicate, onDelete,
}) {
  const items = useFilesStore((s) => s[kind]);
  const Icon = icon;
  return (
    <div>
      <div className="group flex items-center">
        <button
          onClick={onToggle}
          className={`
            flex-1 flex items-center ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'} py-1.5 rounded-md text-sm text-left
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
        {!collapsed && (
          <button
            onClick={(e) => { e.stopPropagation(); onNew(kind); }}
            className="opacity-0 group-hover:opacity-100 focus:opacity-100 p-1 mr-1 rounded
              text-muted-foreground hover:text-foreground hover:bg-muted transition-opacity"
            title={`New ${label.toLowerCase().replace(/s$/, '')}`}
            aria-label={`New ${label}`}
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={2} />
          </button>
        )}
      </div>
      {!collapsed && expanded && (
        <div className="mt-0.5 space-y-px">
          {items.length === 0 && (
            <div className="pl-9 pr-3 py-1 text-xs text-muted-foreground/50 italic">
              none yet
            </div>
          )}
          {items.map((item) => (
            <FileRow
              key={item.slug}
              kind={kind}
              item={item}
              collapsed={collapsed}
              onRename={onRename}
              onDuplicate={onDuplicate}
              onDelete={onDelete}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function ThreadRow({
  conversation,
  active,
  onSelect,
  collapsed,
  onHover,
  onLeave,
  preview,
  isHovered,
}) {
  const isPinned = usePinsStore((s) => s.isThreadPinned(conversation.id));
  const pinThread = usePinsStore((s) => s.pinThread);
  const unpinThread = usePinsStore((s) => s.unpinThread);

  const ticker = extractTicker(conversation.title)?.toUpperCase();
  const updatedLabel = formatRelativeTime(conversation.updated_at);

  const baseButtonClasses = `
    w-full text-left rounded-md transition-colors duration-fast
    ${active ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:text-foreground hover:bg-muted/80'}
  `;

  const handleMouseEnter = () => {
    if (!collapsed && onHover) onHover(conversation);
  };

  const handleMouseLeave = () => {
    if (!collapsed && onLeave) onLeave();
  };

  if (collapsed) {
    return (
      <PinMenu
        isPinned={isPinned}
        onPin={() => pinThread(conversation.id)}
        onUnpin={() => unpinThread(conversation.id)}
      >
        <button
          onClick={onSelect}
          className={`${baseButtonClasses} flex items-center justify-center px-2 py-2`}
          title={`${conversation.short_name || `C${conversation.id}`}: ${conversation.title || 'Untitled'}`}
        >
          <MessageSquare className="h-4 w-4" strokeWidth={active ? 2.25 : 1.75} />
        </button>
      </PinMenu>
    );
  }

  return (
    <PinMenu
      isPinned={isPinned}
      onPin={() => pinThread(conversation.id)}
      onUnpin={() => unpinThread(conversation.id)}
    >
      <div className="relative" onMouseEnter={handleMouseEnter} onMouseLeave={handleMouseLeave}>
        <button
          onClick={onSelect}
          className={`${baseButtonClasses} flex items-start gap-3 px-3 py-1.5`}
        >
          <MessageSquare className="h-4 w-4 mt-0.5 shrink-0" strokeWidth={active ? 2.25 : 1.75} />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-semibold text-foreground">
                {conversation.short_name || `C${conversation.id}`}
              </span>
              {ticker && (
                <span className="px-1.5 py-0.5 rounded bg-muted/70 text-[10px] font-mono uppercase tracking-wide text-muted-foreground border border-border/60">
                  {ticker}
                </span>
              )}
              {updatedLabel && (
                <span className="text-[11px] text-muted-foreground/70 tabular-nums">
                  {updatedLabel}
                </span>
              )}
            </div>
            <div className="mt-1 text-sm leading-tight text-muted-foreground line-clamp-2">
              {conversation.title || 'Untitled'}
            </div>
          </div>
        </button>
        {isHovered && preview && (
          <ConversationPreviewPopover preview={preview} />
        )}
      </div>
    </PinMenu>
  );
}

function ConversationPreviewPopover({ preview }) {
  return (
    <div className="absolute left-full top-0 ml-3 w-72 p-3 rounded-xl border border-border/60 bg-popover/95 text-popover-foreground shadow-2xl backdrop-blur-sm">
      <div className="space-y-2 text-xs leading-snug">
        {preview.lines.map((line, idx) => (
          <p key={idx} className="text-muted-foreground">
            {line}
          </p>
        ))}
        {preview.updated && (
          <div className="pt-2 text-[10px] uppercase tracking-wide text-muted-foreground/60 border-t border-border/40">
            Updated {preview.updated}
          </div>
        )}
      </div>
    </div>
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
            onClick={() => { setOpen(false); navigate('/logs'); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <FileText className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Agent Logs
          </button>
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
  const [conversationPreviews, setConversationPreviews] = useState({});
  const [hoveredConversationId, setHoveredConversationId] = useState(null);
  const hoverTimeoutRef = useRef(null);
  const [search, setSearch] = useState('');
  const [collapsedGroups, setCollapsedGroups] = useState({
    today: false,
    week: false,
    earlier: true,
  });
  const [historyCollapsed, setHistoryCollapsed] = useState(true);

  const loadAllFiles = useFilesStore((s) => s.loadAll);
  const createFile = useFilesStore((s) => s.createFile);
  const renameFile = useFilesStore((s) => s.renameFile);
  const duplicateFile = useFilesStore((s) => s.duplicateFile);
  const deleteFile = useFilesStore((s) => s.deleteFile);
  const filesAgents = useFilesStore((s) => s.agents);
  const filesSkills = useFilesStore((s) => s.skills);
  const filesInstructions = useFilesStore((s) => s['custom-instructions']);
  const filesMcpServers = useFilesStore((s) => s['mcp-servers']);
  const filesResearch = useFilesStore((s) => s.research);
  const filesViews = useFilesStore((s) => s.views);
  const allFiles = useMemo(
    () => ({
      agents: filesAgents,
      skills: filesSkills,
      'custom-instructions': filesInstructions,
      'mcp-servers': filesMcpServers,
      research: filesResearch,
      views: filesViews,
    }),
    [filesAgents, filesSkills, filesInstructions, filesMcpServers, filesResearch, filesViews],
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

  // CRUD dialog state — null when closed; `{ mode, kind, slug? }` when open.
  // mode ∈ 'new' | 'rename' | 'duplicate' | 'delete'.
  const [fileDialog, setFileDialog] = useState(null);
  const closeDialog = () => setFileDialog(null);

  // Pre-fill suggested slug for duplicate; rename starts with the existing slug.
  const slugSeed = useMemo(() => {
    if (!fileDialog) return '';
    if (fileDialog.mode === 'rename') return fileDialog.slug || '';
    if (fileDialog.mode === 'duplicate') return `${fileDialog.slug || ''}-copy`;
    return '';
  }, [fileDialog]);

  const handleNew = (kind) => setFileDialog({ mode: 'new', kind });
  const handleRename = (kind, slug) => setFileDialog({ mode: 'rename', kind, slug });
  const handleDuplicate = (kind, slug) => setFileDialog({ mode: 'duplicate', kind, slug });
  const handleDelete = (kind, slug) => setFileDialog({ mode: 'delete', kind, slug });

  const dialogTitle = (() => {
    if (!fileDialog) return '';
    const k = fileDialog.kind;
    switch (fileDialog.mode) {
      case 'new': return `New ${k}`;
      case 'rename': return `Rename ${k}/${fileDialog.slug}`;
      case 'duplicate': return `Duplicate ${k}/${fileDialog.slug}`;
      case 'delete': return `Delete ${k}/${fileDialog.slug}?`;
      default: return '';
    }
  })();

  const onSlugSubmit = async (newSlug) => {
    if (!fileDialog) return;
    const { mode, kind, slug } = fileDialog;
    if (mode === 'new') {
      await createFile(kind, newSlug);
      navigate(`/files/${kind}/${newSlug}`);
    } else if (mode === 'rename') {
      await renameFile(kind, slug, newSlug);
      // If the user is viewing the renamed file, follow it to the new URL.
      if (location.pathname === `/files/${kind}/${slug}`) {
        navigate(`/files/${kind}/${newSlug}`, { replace: true });
      }
    } else if (mode === 'duplicate') {
      await duplicateFile(kind, slug, newSlug);
      navigate(`/files/${kind}/${newSlug}`);
    }
  };

  const onDeleteConfirm = async () => {
    if (!fileDialog) return;
    const { kind, slug } = fileDialog;
    await deleteFile(kind, slug);
    // Leave the editor if it was showing the deleted file.
    if (location.pathname === `/files/${kind}/${slug}`) {
      navigate('/', { replace: true });
    }
  };

  useEffect(() => {
    loadConversations();
    loadAllFiles();
  }, [loadConversations, loadAllFiles]);

  useEffect(() => () => clearTimeout(hoverTimeoutRef.current), []);

  const newChat = () => {
    clearMessages();
    navigate('/');
  };

  const handleSelectConversation = (id) => {
    selectConversation(id);
    navigate('/');
  };

  const filtered = useMemo(() => {
    if (!search.trim()) return conversations;
    const query = search.trim().toLowerCase();
    return conversations.filter((conv) => {
      const title = (conv.title || '').toLowerCase();
      const shortName = (conv.short_name || `c${conv.id}`).toLowerCase();
      return title.includes(query) || shortName.includes(query) || (conv.model || '').toLowerCase().includes(query);
    });
  }, [conversations, search]);

  const searchActive = Boolean(search.trim());
  // History is forced open while searching; otherwise it follows the manual
  // toggle. Derived during render so we don't sync state in an effect.
  const historyShown = !historyCollapsed || searchActive;

  const groupedConversations = useMemo(() => {
    const groups = { today: [], week: [], earlier: [] };
    filtered.forEach((conv) => {
      const key = classifyTimestamp(conv.updated_at);
      groups[key].push(conv);
    });
    return groups;
  }, [filtered]);

  const handleHoverConversation = useCallback((conversation) => {
    clearTimeout(hoverTimeoutRef.current);
    setHoveredConversationId(conversation.id);
    if (conversationPreviews[conversation.id]) {
      return;
    }
    hoverTimeoutRef.current = setTimeout(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/chat/conversations/${conversation.id}/messages?limit=5`, { credentials: 'include' });
        if (!res.ok) return;
        const data = await res.json();
        const snippet = buildPreviewSnippet(data || []);
        setConversationPreviews((prev) => ({
          ...prev,
          [conversation.id]: {
            updated: formatRelativeTime(conversation.updated_at),
            lines: snippet.split('\n'),
          },
        }));
      } catch (error) {
        console.error('Failed to load conversation preview', error);
      }
    }, 120);
  }, [conversationPreviews]);

  const handleLeaveConversation = () => {
    clearTimeout(hoverTimeoutRef.current);
    setHoveredConversationId(null);
  };

  const toggleGroupCollapsed = (key) => {
    setCollapsedGroups((prev) => ({
      ...prev,
      [key]: !prev[key],
    }));
  };

  const toggleHistoryCollapsed = () => {
    setHistoryCollapsed((prev) => !prev);
  };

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
        flex flex-col h-full bg-surface/95 border-r border-border/80 shrink-0 transition-all duration-normal
        ${sidebarCollapsed ? 'w-16' : 'w-64'}
      `}
    >
      {/* Header: logo + collapse */}
      <div className={`flex items-center h-12 border-b border-border/80 shrink-0 ${sidebarCollapsed ? 'justify-center px-2' : 'px-4'}`}>
        {!sidebarCollapsed && (
          <div className="flex-1 flex items-center gap-2 min-w-0">
            <span className="h-2 w-2 rounded-full bg-primary shadow-[0_0_8px_hsl(var(--primary)/0.8)] shrink-0" />
            <span className="text-[15px] font-bold tracking-[-0.02em] text-foreground truncate">
              Nirvana
            </span>
          </div>
        )}
        {sidebarCollapsed && (
          <span className="h-7 w-7 rounded-lg bg-primary/15 text-primary ring-1 ring-inset ring-primary/30 flex items-center justify-center font-mono text-sm font-bold">
            N
          </span>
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
        {sidebarCollapsed ? (
          <NavRow
            icon={SearchIcon}
            label="Search"
            onClick={openCommandPalette}
            collapsed={sidebarCollapsed}
            title="Search (⌘K)"
          />
        ) : (
          <div className="px-2">
            <div className="relative">
              <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search conversations"
                className="w-full bg-muted/70 border border-border/60 rounded-lg pl-8 pr-3 py-1.5 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-2 focus:ring-primary/40 focus:border-border/70"
              />
            </div>
          </div>
        )}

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
            onHover={handleHoverConversation}
            onLeave={handleLeaveConversation}
            preview={conversationPreviews[c.id]}
            isHovered={hoveredConversationId === c.id}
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
              <button
                onClick={() => navigate(`/files/${kind}/${file.slug}`)}
                className="flex items-center gap-3 px-3 py-1.5 rounded-md text-sm w-full text-left text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast"
                title={file.description || file.slug}
              >
                {Icon && <Icon className="h-[16px] w-[16px] shrink-0" strokeWidth={1.75} />}
                <span className="truncate">{file.name || file.slug}</span>
              </button>
            </PinMenu>
          );
        })}

        {/* Conversation history */}
        {!sidebarCollapsed && (
          <div className="space-y-1">
            <SectionHeader
              label="History"
              action={
                <button
                  type="button"
                  onClick={toggleHistoryCollapsed}
                  className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wide text-primary hover:text-primary/80"
                >
                  <HistoryIcon className="h-3 w-3" />
                  {historyShown ? 'Hide' : 'Show'}
                </button>
              }
            />
            {!historyShown && (
              <button
                type="button"
                onClick={toggleHistoryCollapsed}
                className="mx-3 mb-2 flex items-center justify-between rounded-lg border border-dashed border-border/60 px-3 py-2 text-xs text-muted-foreground hover:text-foreground hover:border-border"
              >
                <span>Conversation history hidden</span>
                <span className="text-[11px] uppercase tracking-wide text-primary">Show</span>
              </button>
            )}
          </div>
        )}

        {!sidebarCollapsed && historyShown && (
          GROUP_KEYS.map((key) => {
            const items = groupedConversations[key];
            if (!items || items.length === 0) return null;
            const collapsed = !searchActive && collapsedGroups[key];
            const visibleItems = collapsed ? items.slice(0, COLLAPSED_GROUP_LIMIT) : items;
            const hiddenCount = items.length - visibleItems.length;
            return (
              <div key={key} className="space-y-1">
                <SectionHeader
                  label={GROUP_LABELS[key]}
                  action={
                    !searchActive && items.length > COLLAPSED_GROUP_LIMIT ? (
                      <button
                        type="button"
                        onClick={() => toggleGroupCollapsed(key)}
                        className="text-[10px] uppercase tracking-wide text-primary hover:text-primary/80"
                      >
                        {collapsed ? `Show ${hiddenCount} more` : 'Collapse'}
                      </button>
                    ) : null
                  }
                />
                {visibleItems.map((c) => (
                  <ThreadRow
                    key={c.id}
                    conversation={c}
                    active={currentConversationId === c.id && location.pathname === '/'}
                    onSelect={() => handleSelectConversation(c.id)}
                    collapsed={sidebarCollapsed}
                    onHover={handleHoverConversation}
                    onLeave={handleLeaveConversation}
                    preview={conversationPreviews[c.id]}
                    isHovered={hoveredConversationId === c.id}
                  />
                ))}
                {collapsed && hiddenCount > 0 && (
                  <div className="px-3 pb-2 text-[11px] text-muted-foreground/60">
                    Showing {visibleItems.length} of {items.length}
                  </div>
                )}
              </div>
            );
          })
        )}
        {!sidebarCollapsed && filtered.length === 0 && (
          <div className="px-3 pb-1 text-xs text-muted-foreground/50 italic">
            No matches
          </div>
        )}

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
            onNew={handleNew}
            onRename={handleRename}
            onDuplicate={handleDuplicate}
            onDelete={handleDelete}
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

      {/* File CRUD dialogs (lifted so any FileRow / folder header can open them) */}
      <SlugDialog
        open={fileDialog?.mode === 'new' || fileDialog?.mode === 'rename' || fileDialog?.mode === 'duplicate'}
        title={dialogTitle}
        description={
          fileDialog?.mode === 'new'
            ? 'Choose a slug. Lowercase letters, digits, and hyphens.'
            : fileDialog?.mode === 'rename'
              ? 'Renaming changes the file path; existing threads referencing this slug will lose the link.'
              : 'Choose a slug for the copy.'
        }
        initialSlug={slugSeed}
        submitLabel={
          fileDialog?.mode === 'rename' ? 'Rename'
            : fileDialog?.mode === 'duplicate' ? 'Duplicate'
            : 'Create'
        }
        onSubmit={onSlugSubmit}
        onClose={closeDialog}
      />
      <ConfirmDialog
        open={fileDialog?.mode === 'delete'}
        title={dialogTitle}
        description="This permanently removes the file from disk. Pinned references will drop silently; any thread bound to this slug will simply lose access to it."
        confirmLabel="Delete"
        onConfirm={onDeleteConfirm}
        onClose={closeDialog}
      />
    </aside>
  );
}

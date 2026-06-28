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
  ContextMenuSeparator,
  ContextMenuTrigger,
} from '../ui/context-menu';
import SlugDialog from '../workspace/SlugDialog';
import ConfirmDialog from '../workspace/ConfirmDialog';
import {
  Plus,
  Search,
  Pin,
  PinOff,
  Pencil,
  Copy,
  Trash2,
  MessageSquare,
  BarChart3,
  Briefcase,
  PieChart,
  Compass,
  CalendarDays,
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
  ScrollText,
  BookOpen,
  LayoutDashboard,
} from 'lucide-react';

const DASHBOARDS = [
  { label: 'Watchlists', path: '/watchlists', icon: BarChart3 },
  { label: 'Portfolio', path: '/portfolio', icon: Briefcase },
  { label: 'ETF', path: '/etf', icon: PieChart },
  { label: 'Calendar', path: '/calendar', icon: CalendarDays },
  { label: 'Discover', path: '/discover', icon: Compass },
  { label: 'Logs', path: '/logs', icon: ScrollText },
];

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

  const target = kind === 'views' ? `/views/${item.slug}` : `/files/${kind}/${item.slug}`;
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
        label={
          <>
            <span className="font-mono text-xs font-semibold mr-2">
              {conversation.short_name || `C${conversation.id}`}
            </span>
            <span className="truncate text-muted-foreground">
              {conversation.title || 'Untitled'}
            </span>
          </>
        }
        active={active}
        onClick={onSelect}
        collapsed={collapsed}
        title={`${conversation.short_name || `C${conversation.id}`} — ${conversation.title || 'Untitled'}`}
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
  const createFile = useFilesStore((s) => s.createFile);
  const renameFile = useFilesStore((s) => s.renameFile);
  const duplicateFile = useFilesStore((s) => s.duplicateFile);
  const deleteFile = useFilesStore((s) => s.deleteFile);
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

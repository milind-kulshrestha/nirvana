import { useEffect, useMemo, useState, useRef, useCallback } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import useLayoutStore from '../../stores/layoutStore';
import useChatStore from '../../stores/chatStore';
import useFilesStore from '../../stores/filesStore';
import usePinsStore from '../../stores/pinsStore';
import SlugDialog from '../workspace/SlugDialog';
import DeleteImpactDialog from '../workspace/DeleteImpactDialog';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/dialog';
import { Button } from '../ui/button';
import {
  Plus,
  Search as SearchIcon,
  Pin,
  MessageSquare,
  FileText,
  ChevronDown,
  ChevronRight,
  PanelLeftClose,
  PanelLeftOpen,
  History as HistoryIcon,
} from 'lucide-react';
import { API_BASE } from '../../config';
import {
  GROUP_KEYS,
  GROUP_LABELS,
  COLLAPSED_GROUP_LIMIT,
  classifyTimestamp,
  formatRelativeTime,
  buildPreviewSnippet,
} from './sidebarUtils';
import {
  FILE_FOLDERS,
  CONFIG_FOLDER,
  FOLDER_ICON_BY_KIND,
} from './sidebar/sidebarConstants';
import {
  PinMenu,
  FileRow,
  FileFolder,
  ConfigFolder,
} from './sidebar/SidebarFilesTree';
import ThreadRow from './sidebar/SidebarThreadRow';
import UserPopover from './sidebar/SidebarUserPopover';

export { FileRow };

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
    flex items-center gap-2.5 ${indent ? 'pl-7 pr-3' : 'px-3'} py-1.5 rounded-lg text-[13px] w-full text-left
    transition-colors duration-fast
    ${active
      ? 'bg-primary/[0.10] text-primary font-medium ring-1 ring-inset ring-primary/25'
      : 'text-muted-foreground hover:text-foreground hover:bg-accent/70'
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

export default function LeftSidebar() {
  const sidebarCollapsed = useLayoutStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useLayoutStore((s) => s.toggleSidebar);
  const openCommandPalette = useLayoutStore((s) => s.openCommandPalette);
  const showDesk = useLayoutStore((s) => s.showDesk);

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
  const loadKind = useFilesStore((s) => s.loadKind);
  const createFile = useFilesStore((s) => s.createFile);
  const renameFile = useFilesStore((s) => s.renameFile);
  const duplicateFile = useFilesStore((s) => s.duplicateFile);
  const deleteFile = useFilesStore((s) => s.deleteFile);
  const createSkillSubfile = useFilesStore((s) => s.createSkillSubfile);
  const deleteSkillSubfile = useFilesStore((s) => s.deleteSkillSubfile);
  const filesAgents = useFilesStore((s) => s.agents);
  const filesSkills = useFilesStore((s) => s.skills);
  const filesInstructions = useFilesStore((s) => s['custom-instructions']);
  const filesMcpServers = useFilesStore((s) => s['mcp-servers']);
  const filesResearch = useFilesStore((s) => s.research);
  const filesViews = useFilesStore((s) => s.views);
  const filesConfig = useFilesStore((s) => s.config);
  const allFiles = useMemo(
    () => ({
      agents: filesAgents,
      skills: filesSkills,
      'custom-instructions': filesInstructions,
      'mcp-servers': filesMcpServers,
      research: filesResearch,
      views: filesViews,
      config: filesConfig,
    }),
    [filesAgents, filesSkills, filesInstructions, filesMcpServers, filesResearch, filesViews, filesConfig],
  );

  const pinnedThreadIds = usePinsStore((s) => s.threadIds);
  const pinnedFiles = usePinsStore((s) => s.files);

  // Folder expand/collapse — local to session.
  const [foldersExpanded, setFoldersExpanded] = useState({
    agents: false,
    skills: false,
    'custom-instructions': false,
    'mcp-servers': false,
    research: false,
    views: false,
    config: false,
  });

  // Subfile creation dialog for skills (references/, scripts/, templates/).
  const [subfileDialog, setSubfileDialog] = useState(null);
  const [subfileFolder, setSubfileFolder] = useState('references');
  const [subfileName, setSubfileName] = useState('');
  const [subfileError, setSubfileError] = useState(null);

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
  const handleNewSubfile = (slug) => {
    setSubfileFolder('references');
    setSubfileName('');
    setSubfileError(null);
    setSubfileDialog({ slug });
  };
  const handleDeleteSubfile = async (slug, subpath) => {
    if (!window.confirm(`Delete skills/${slug}/${subpath}?`)) return;
    await deleteSkillSubfile(slug, subpath);
    if (location.pathname === `/files/skills/${slug}/file/${subpath}`) {
      navigate(`/files/skills/${slug}`, { replace: true });
    }
  };
  const handleSubfileSubmit = async (e) => {
    e.preventDefault();
    if (!subfileDialog) return;
    const clean = subfileName.trim().replace(/^\/+/, '');
    if (!clean) {
      setSubfileError('Enter a filename (e.g. notes.md or calc.py).');
      return;
    }
    const subpath = `${subfileFolder}/${clean}`;
    try {
      const starter =
        subfileFolder === 'scripts'
          ? `# Helper script for ${subfileDialog.slug}\n`
          : `# ${clean}\n`;
      await createSkillSubfile(subfileDialog.slug, subpath, starter);
      const targetSlug = subfileDialog.slug;
      setSubfileDialog(null);
      navigate(`/files/skills/${targetSlug}/file/${subpath}`);
    } catch (err) {
      setSubfileError(err.message || 'Failed to create file');
    }
  };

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
    usePinsStore.getState().unpinFile(kind, slug);
    // Prune client-side chat composition state so deleted items don't linger.
    const chat = useChatStore.getState();
    if (kind === 'agents' && chat.selectedAgent === slug) {
      chat.setSelectedAgent(null);
    } else if (kind === 'skills' && chat.selectedSkills.includes(slug)) {
      chat.setSelectedSkills(chat.selectedSkills.filter((s) => s !== slug));
    } else if (
      kind === 'custom-instructions' &&
      chat.selectedInstructions.includes(slug)
    ) {
      chat.setSelectedInstructions(
        chat.selectedInstructions.filter((s) => s !== slug),
      );
    } else if (
      kind === 'mcp-servers' &&
      Array.isArray(chat.selectedMcpServers) &&
      chat.selectedMcpServers.includes(slug)
    ) {
      chat.setSelectedMcpServers(
        chat.selectedMcpServers.filter((s) => s !== slug),
      );
    }
    // Refresh sibling kinds whose frontmatter/workflows may have been stripped.
    if (kind !== 'agents') loadKind('agents');
    if (kind !== 'views') loadKind('views');
    // Leave the editor if it was showing the deleted file (or a subfile of it).
    if (
      location.pathname === `/files/${kind}/${slug}` ||
      location.pathname.startsWith(`/files/${kind}/${slug}/`)
    ) {
      navigate('/', { replace: true });
    }
  };

  useEffect(() => {
    loadConversations();
    loadAllFiles();
  }, [loadConversations, loadAllFiles]);

  useEffect(() => () => clearTimeout(hoverTimeoutRef.current), []);

  const goToDesk = () => {
    showDesk();
    navigate('/');
  };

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
        flex flex-col h-full bg-surface-1 border-r border-border/80 shrink-0 transition-all duration-normal
        ${sidebarCollapsed ? 'w-16' : 'w-64'}
      `}
    >
      {/* Header: logo + collapse */}
      <div className={`flex items-center h-12 border-b border-border/80 shrink-0 ${sidebarCollapsed ? 'justify-center px-2' : 'px-4'}`}>
        {!sidebarCollapsed && (
          <button
            type="button"
            onClick={goToDesk}
            title="Go to Desk"
            aria-label="Nirvana — Go to Desk"
            className="flex-1 flex items-center gap-2 min-w-0 text-left rounded-md -ml-1.5 px-1.5 py-1 hover:bg-accent/60 transition-colors duration-fast cursor-pointer"
          >
            <span className="h-2 w-2 rounded-full bg-primary shadow-[0_0_8px_hsl(var(--primary)/0.8)] shrink-0" />
            <span className="text-[15px] font-bold tracking-[-0.02em] text-foreground truncate">
              Nirvana
            </span>
          </button>
        )}
        {sidebarCollapsed && (
          <button
            type="button"
            onClick={goToDesk}
            title="Go to Desk"
            aria-label="Nirvana — Go to Desk"
            className="h-7 w-7 rounded-lg bg-primary/15 text-primary ring-1 ring-inset ring-primary/30 hover:bg-primary/25 flex items-center justify-center font-mono text-sm font-bold transition-colors duration-fast cursor-pointer"
          >
            N
          </button>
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
        {/* New thread / Search */}
        <NavRow
          icon={Plus}
          label="New thread"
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
                className="w-full bg-card/80 border border-border/80 rounded-lg pl-8 pr-3 py-1.5 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary/50 transition-all"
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
            expanded={Boolean(foldersExpanded[f.kind])}
            onToggle={() =>
              setFoldersExpanded((s) => ({ ...s, [f.kind]: !s[f.kind] }))
            }
            collapsed={sidebarCollapsed}
            onNew={handleNew}
            onRename={handleRename}
            onDuplicate={handleDuplicate}
            onDelete={handleDelete}
            onNewSubfile={f.kind === 'skills' ? handleNewSubfile : undefined}
            onDeleteSubfile={f.kind === 'skills' ? handleDeleteSubfile : undefined}
          />
        ))}

        {/* System configuration files (~/.nirvana/config/*) */}
        {!sidebarCollapsed && <SectionHeader label="System" />}
        <ConfigFolder
          icon={CONFIG_FOLDER.icon}
          label={CONFIG_FOLDER.label}
          expanded={Boolean(foldersExpanded.config)}
          onToggle={() =>
            setFoldersExpanded((s) => ({ ...s, config: !s.config }))
          }
          collapsed={sidebarCollapsed}
        />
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
      <DeleteImpactDialog
        open={fileDialog?.mode === 'delete'}
        kind={fileDialog?.kind}
        slug={fileDialog?.slug}
        onConfirm={onDeleteConfirm}
        onClose={closeDialog}
      />

      <Dialog
        open={Boolean(subfileDialog)}
        onOpenChange={(o) => !o && setSubfileDialog(null)}
      >
        <DialogContent className="max-w-sm">
          <form onSubmit={handleSubfileSubmit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Add file to skills/{subfileDialog?.slug}</DialogTitle>
              <DialogDescription>
                Create a file under references/, scripts/, or templates/.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-2">
              <div className="flex gap-1.5">
                {['references', 'scripts', 'templates'].map((dir) => (
                  <button
                    key={dir}
                    type="button"
                    onClick={() => setSubfileFolder(dir)}
                    className={`px-2.5 py-1 rounded-md text-xs font-mono border transition-colors ${
                      subfileFolder === dir
                        ? 'bg-primary/15 border-primary text-primary font-medium'
                        : 'border-border text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {dir}/
                  </button>
                ))}
              </div>
              <input
                value={subfileName}
                onChange={(e) => {
                  setSubfileName(e.target.value);
                  setSubfileError(null);
                }}
                placeholder={subfileFolder === 'scripts' ? 'helper.py' : 'guide.md'}
                autoFocus
                className="w-full px-3 py-1.5 rounded-md border border-border bg-background text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary/30"
              />
              {subfileError && (
                <p className="text-xs text-destructive">{subfileError}</p>
              )}
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="ghost"
                onClick={() => setSubfileDialog(null)}
              >
                Cancel
              </Button>
              <Button type="submit">Create file</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </aside>
  );
}

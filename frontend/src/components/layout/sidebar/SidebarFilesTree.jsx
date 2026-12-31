import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import useFilesStore from '../../../stores/filesStore';
import usePinsStore from '../../../stores/pinsStore';
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from '../../ui/context-menu';
import {
  Plus,
  Pin,
  PinOff,
  Pencil,
  Copy,
  Trash2,
  ChevronDown,
  ChevronRight,
  FileCode2,
  FolderPlus,
  RotateCw,
} from 'lucide-react';
import { CONFIG_ICON_BY_SLUG } from './sidebarConstants';

export function PinMenu({ isPinned, onPin, onUnpin, children }) {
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

function FileMenu({
  kind,
  slug,
  isPinned,
  onPin,
  onUnpin,
  onRename,
  onDuplicate,
  onDelete,
  onNewSubfile,
  children,
}) {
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
        {kind === 'skills' && onNewSubfile && (
          <ContextMenuItem onSelect={() => onNewSubfile(slug)}>
            <FolderPlus className="h-4 w-4" strokeWidth={1.75} />
            Add file (scripts/references)
          </ContextMenuItem>
        )}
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
          Delete & clean harness
        </ContextMenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}

export function FileRow({
  kind,
  item,
  collapsed,
  onRename,
  onDuplicate,
  onDelete,
  onNewSubfile,
  onDeleteSubfile,
}) {
  const isPinned = usePinsStore((s) => s.isFilePinned(kind, item.slug));
  const pinFile = usePinsStore((s) => s.pinFile);
  const unpinFile = usePinsStore((s) => s.unpinFile);
  const skillTree = useFilesStore((s) =>
    kind === 'skills' ? s.skillTrees[item.slug] : null,
  );
  const loadSkillTree = useFilesStore((s) => s.loadSkillTree);
  const navigate = useNavigate();
  const location = useLocation();
  const [skillExpanded, setSkillExpanded] = useState(false);

  if (collapsed) return null;

  const target = `/files/${kind}/${item.slug}`;
  const active = location.pathname === target;
  const isSkill = kind === 'skills';

  const toggleSkillDir = (e) => {
    e.stopPropagation();
    const next = !skillExpanded;
    setSkillExpanded(next);
    if (next) {
      loadSkillTree(item.slug);
    }
  };

  return (
    <div>
      <FileMenu
        kind={kind}
        slug={item.slug}
        isPinned={isPinned}
        onPin={() => pinFile(kind, item.slug)}
        onUnpin={() => unpinFile(kind, item.slug)}
        onRename={onRename}
        onDuplicate={onDuplicate}
        onDelete={onDelete}
        onNewSubfile={onNewSubfile}
      >
        <div
          className={`group flex items-center rounded-md transition-colors duration-fast ${
            active
              ? 'bg-primary/10 text-primary font-medium'
              : 'text-muted-foreground/80 hover:text-foreground hover:bg-muted'
          }`}
        >
          <button
            onClick={() => navigate(target)}
            className={`
              flex-1 flex items-center gap-1.5 min-w-0 ${isSkill ? 'pl-6' : 'pl-9'} pr-1 py-1 text-sm text-left truncate
              ${active ? 'text-primary font-medium' : ''}
            `}
            title={item.description || item.slug}
          >
            {isSkill && (
              <span
                role="button"
                tabIndex={-1}
                onClick={toggleSkillDir}
                className="p-0.5 -ml-1 rounded hover:bg-background/60 text-muted-foreground/70 shrink-0"
                title="Expand skill directory"
              >
                {skillExpanded ? (
                  <ChevronDown className="h-3 w-3" strokeWidth={2} />
                ) : (
                  <ChevronRight className="h-3 w-3" strokeWidth={2} />
                )}
              </span>
            )}
            <span className="truncate">{item.name || item.slug}</span>
          </button>
          <div className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 flex items-center pr-1 shrink-0 transition-opacity">
            {isSkill && onNewSubfile && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onNewSubfile(item.slug);
                }}
                className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-background/60"
                title="Add file to skill"
                aria-label={`Add file to ${item.slug}`}
              >
                <Plus className="h-3 w-3" strokeWidth={2} />
              </button>
            )}
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onDelete(kind, item.slug);
              }}
              className="p-1 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10"
              title={`Delete ${kind}/${item.slug}`}
              aria-label={`Delete ${item.slug}`}
            >
              <Trash2 className="h-3 w-3" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      </FileMenu>

      {isSkill && skillExpanded && (
        <div className="mt-0.5 space-y-px pl-5">
          {(skillTree || [{ path: 'SKILL.md', name: 'SKILL.md' }]).map((entry) => {
            const subTarget =
              entry.path === 'SKILL.md'
                ? `/files/skills/${item.slug}`
                : `/files/skills/${item.slug}/file/${entry.path}`;
            const subActive = location.pathname === subTarget;
            const deletable = entry.path !== 'SKILL.md';
            return (
              <div
                key={entry.path}
                className={`group/sub flex items-center rounded-md transition-colors duration-fast ${
                  subActive
                    ? 'bg-primary/10 text-primary font-medium'
                    : 'text-muted-foreground/75 hover:text-foreground hover:bg-muted'
                }`}
              >
                <button
                  type="button"
                  onClick={() => navigate(subTarget)}
                  className="flex-1 flex items-center gap-1.5 min-w-0 pl-5 pr-1 py-0.5 text-xs font-mono text-left truncate"
                  title={`skills/${item.slug}/${entry.path}`}
                >
                  <FileCode2 className="h-3 w-3 shrink-0 opacity-70" />
                  <span className="truncate">{entry.path}</span>
                </button>
                {deletable && onDeleteSubfile && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteSubfile(item.slug, entry.path);
                    }}
                    className="opacity-0 group-hover/sub:opacity-100 p-1 mr-1 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                    title={`Delete ${entry.path}`}
                  >
                    <Trash2 className="h-3 w-3" strokeWidth={1.75} />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function FileFolder({
  kind,
  label,
  icon,
  expanded,
  onToggle,
  collapsed,
  onNew,
  onRename,
  onDuplicate,
  onDelete,
  onNewSubfile,
  onDeleteSubfile,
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
          {!collapsed &&
            (expanded ? (
              <ChevronDown className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            ))}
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
            onClick={(e) => {
              e.stopPropagation();
              onNew(kind);
            }}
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
              onNewSubfile={onNewSubfile}
              onDeleteSubfile={onDeleteSubfile}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export function ConfigFolder({ icon: Icon, label, expanded, onToggle, collapsed }) {
  const items = useFilesStore((s) => s.config) || [];
  const loading = useFilesStore((s) => Boolean(s.loading?.config));
  const error = useFilesStore((s) => s.errors?.config);
  const loadKind = useFilesStore((s) => s.loadKind);
  const navigate = useNavigate();
  const location = useLocation();

  // Auto-fetch on expand if empty (covers Vite HMR where LeftSidebar didn't remount).
  useEffect(() => {
    if (expanded && items.length === 0 && !loading && !error) {
      loadKind('config');
    }
  }, [expanded, items.length, loading, error, loadKind]);

  return (
    <div>
      <button
        onClick={onToggle}
        className={`
          w-full flex items-center ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'} py-1.5 rounded-md text-sm text-left
          text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast
        `}
        title={collapsed ? label : undefined}
      >
        {!collapsed &&
          (expanded ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
          ))}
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
          {loading && items.length === 0 && (
            <div className="pl-8 pr-3 py-1 text-xs text-muted-foreground/60 italic">
              Loading config…
            </div>
          )}
          {!loading && error && items.length === 0 && (
            <div className="mx-3 my-1 rounded-md border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-[11px] text-destructive space-y-1">
              <div>
                {error === 'HTTP 404'
                  ? 'Backend needs a restart to serve /api/files/config.'
                  : `Failed to load config (${error}).`}
              </div>
              <button
                type="button"
                onClick={() => loadKind('config')}
                className="inline-flex items-center gap-1 text-[11px] font-medium underline hover:opacity-80"
              >
                <RotateCw className="h-3 w-3" />
                Retry
              </button>
            </div>
          )}
          {items.map((item) => {
            const target = `/files/config/${item.slug}`;
            const active = location.pathname === target;
            const ItemIcon = CONFIG_ICON_BY_SLUG[item.slug] || FileCode2;
            return (
              <button
                key={item.slug}
                onClick={() => navigate(target)}
                className={`
                  flex items-center gap-2 pl-8 pr-3 py-1 text-xs font-mono w-full text-left truncate rounded-md transition-colors duration-fast
                  ${
                    active
                      ? 'bg-primary/10 text-primary font-medium'
                      : 'text-muted-foreground/80 hover:text-foreground hover:bg-muted'
                  }
                `}
                title={item.description || item.filename}
              >
                <ItemIcon className="h-3.5 w-3.5 shrink-0 opacity-75" strokeWidth={1.75} />
                <span className="truncate">{item.name}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

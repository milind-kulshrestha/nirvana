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
} from 'lucide-react';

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

export function FileFolder({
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

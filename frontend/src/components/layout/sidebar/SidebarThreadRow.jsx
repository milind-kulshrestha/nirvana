import { MessageSquare } from 'lucide-react';
import usePinsStore from '../../../stores/pinsStore';
import { extractTicker, formatRelativeTime } from '../sidebarUtils';
import { PinMenu } from './SidebarFilesTree';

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

export default function ThreadRow({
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
    relative w-full text-left rounded-lg transition-colors duration-fast
    ${active
      ? 'bg-primary/[0.10] text-primary ring-1 ring-inset ring-primary/25'
      : 'text-muted-foreground hover:text-foreground hover:bg-accent/60'}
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

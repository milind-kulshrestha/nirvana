import { useEffect, useRef, useState } from 'react';
import useChatStore from '../../stores/chatStore';
import useCanvasStore from '../../stores/canvasStore';
import CanvasBlock from './CanvasBlock';
import ErrorBoundary from '../ErrorBoundary';
import { StickyNote, ArrowDown } from 'lucide-react';
import { isPinnedToBottom } from '../../lib/scroll';

export default function CanvasStream() {
  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const { blocks, syncFromMessages, addNote } = useCanvasStore();
  const scrollRef = useRef(null);
  const [isPinned, setIsPinned] = useState(true); // start pinned so the first stream follows

  const hasBlocks = blocks.length > 0;
  // Offer "Jump to latest" whenever the reader has scrolled away from the end
  // and there is content below. Derived — no setState in an effect.
  const showJump = !isPinned && hasBlocks;

  // Sync blocks whenever messages change
  useEffect(() => {
    syncFromMessages(messages);
  }, [messages, syncFromMessages]);

  const scrollToBottom = () => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  };

  // Follow the stream only while the reader is parked at the bottom. If they've
  // scrolled up mid-read, nothing moves.
  useEffect(() => {
    if (isPinned) scrollToBottom();
  }, [blocks, isStreaming, isPinned]);

  const onScroll = () => setIsPinned(isPinnedToBottom(scrollRef.current));

  return (
    <div ref={scrollRef} onScroll={onScroll} className="relative flex-1 overflow-y-auto bg-background">
      <div className="max-w-[860px] mx-auto px-4 sm:px-8 py-8">
        <div className="relative pl-6 sm:pl-10 space-y-6">
          {hasBlocks && (
            <div
              className="absolute left-2 sm:left-4 top-2 bottom-8 w-px bg-border/60 pointer-events-none"
              aria-hidden="true"
            />
          )}

          {blocks.map((block) => (
            <ErrorBoundary key={block.id}>
              <CanvasBlock block={block} />
            </ErrorBoundary>
          ))}

          {/* Add note button — appears after last block */}
          {hasBlocks && !isStreaming && (
            <div className="pl-2 sm:pl-4">
              <button
                onClick={() => addNote()}
                className="inline-flex items-center gap-1.5 rounded-full border border-dashed border-border/60 bg-background/80 px-3 py-1.5 text-[11px] text-muted-foreground transition-colors duration-fast hover:border-border hover:text-foreground"
              >
                <StickyNote className="h-3 w-3" />
                Add note
              </button>
            </div>
          )}

          <div className="h-2" />
        </div>
      </div>

      {/* Jump to latest — only while the reader has scrolled away from a live stream. */}
      {showJump && (
        <button
          onClick={scrollToBottom}
          className="absolute bottom-4 left-1/2 -translate-x-1/2 inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground shadow-md transition-colors duration-fast hover:bg-muted"
        >
          <ArrowDown className="h-3.5 w-3.5" />
          Jump to latest
        </button>
      )}
    </div>
  );
}

import { useEffect, useRef } from 'react';
import useChatStore from '../../stores/chatStore';
import useCanvasStore from '../../stores/canvasStore';
import CanvasBlock from './CanvasBlock';
import ErrorBoundary from '../ErrorBoundary';
import { StickyNote } from 'lucide-react';

export default function CanvasStream() {
  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const { blocks, syncFromMessages, addNote } = useCanvasStore();
  const endRef = useRef(null);

  const hasBlocks = blocks.length > 0;

  // Sync blocks whenever messages change
  useEffect(() => {
    syncFromMessages(messages);
  }, [messages, syncFromMessages]);

  // Auto-scroll on new content
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [blocks, isStreaming]);

  return (
    <div className="flex-1 overflow-y-auto bg-background">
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

          <div ref={endRef} className="h-2" />
        </div>
      </div>
    </div>
  );
}

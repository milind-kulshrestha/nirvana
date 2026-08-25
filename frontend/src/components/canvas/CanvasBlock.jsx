import { useState } from 'react';
import useCanvasStore from '../../stores/canvasStore';
import MessageBlock from './blocks/MessageBlock';
import NoteBlock from './blocks/NoteBlock';
import VerifierDisclosureBlock from './blocks/VerifierDisclosureBlock';
import { Pin, PinOff, Trash2, GripVertical, Copy, Check } from 'lucide-react';

const BLOCK_RENDERERS = {
  message: MessageBlock,
  note: NoteBlock,
};

export default function CanvasBlock({ block }) {
  const { removeBlock, togglePin } = useCanvasStore();
  const [hovered, setHovered] = useState(false);
  const [copied, setCopied] = useState(false);

  // Disclosure blocks render as a bare callout — no toolbar, no role badge.
  if (block.type === 'verifier_disclosure') {
    return (
      <div className="pl-6">
        <VerifierDisclosureBlock block={block} />
      </div>
    );
  }

  const Renderer = BLOCK_RENDERERS[block.type];
  if (!Renderer) return null;

  const canDelete = block.type === 'note' || !block.sourceMessageId;
  const isPinned = block.metadata?.pinned;

  const handleCopy = async () => {
    const text = block.content?.text || '';
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore
    }
  };

  return (
    <div
      className="group relative pl-6"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      {/* Hover toolbar */}
      <div className={`absolute -left-10 top-0 flex flex-col gap-0.5 transition-opacity duration-fast ${hovered ? 'opacity-100' : 'opacity-0'}`}>
        <button
          className="p-1 rounded text-muted-foreground/40 hover:text-muted-foreground hover:bg-muted transition-colors"
          title="Drag to reorder"
        >
          <GripVertical className="h-3.5 w-3.5" />
        </button>
        <button
          onClick={() => togglePin(block.id)}
          className={`p-1 rounded transition-colors ${
            isPinned
              ? 'text-warning hover:text-warning/70 hover:bg-warning/10'
              : 'text-muted-foreground/40 hover:text-warning hover:bg-warning/10'
          }`}
          title={isPinned ? 'Unpin' : 'Pin'}
        >
          {isPinned ? <PinOff className="h-3.5 w-3.5" /> : <Pin className="h-3.5 w-3.5" />}
        </button>
        <button
          onClick={handleCopy}
          className="p-1 rounded text-muted-foreground/40 hover:text-foreground hover:bg-muted transition-colors"
          title="Copy as markdown"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
        </button>
        {canDelete && (
          <button
            onClick={() => removeBlock(block.id)}
            className="p-1 rounded text-muted-foreground/40 hover:text-destructive hover:bg-destructive/10 transition-colors"
            title="Remove"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {/* Pin indicator */}
      {isPinned && !hovered && (
        <div className="absolute -left-3 top-0.5">
          <Pin className="h-3 w-3 text-warning/70" />
        </div>
      )}

      {/* Block content */}
      {/* P5 (#116, finding 6): flat card — no backdrop blur, no tinted border.
          The role badge alone signals who spoke. */}
      <div className="relative rounded-xl border border-border bg-card shadow-sm">
        {block.role && (
          <span
            className={`absolute -left-5 top-3 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide shadow-sm ${
              block.role === 'assistant'
                ? 'bg-primary/15 text-primary'
                : block.role === 'user'
                  ? 'bg-muted text-muted-foreground'
                  : 'bg-muted text-muted-foreground'
            }`}
          >
            {block.role === 'assistant' ? 'Agent' : block.role === 'user' ? 'You' : 'Note'}
          </span>
        )}

        <div className="p-5">
          <Renderer block={block} />
        </div>
      </div>
    </div>
  );
}

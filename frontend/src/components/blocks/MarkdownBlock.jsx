import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

// Prose styling mirrors the canvas MessageBlock so agent-authored artifacts
// read the same as agent chat output.
export default function MarkdownBlock({ block }) {
  return (
    <div className="prose prose-sm max-w-none prose-headings:text-foreground prose-p:text-foreground prose-strong:text-foreground prose-li:text-foreground prose-code:text-primary prose-code:bg-muted prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-xs">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>
        {block?.content || ''}
      </ReactMarkdown>
    </div>
  );
}

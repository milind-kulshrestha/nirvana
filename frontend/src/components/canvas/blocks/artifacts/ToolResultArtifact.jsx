import { artifactRegistry } from './artifactRegistry';

// Entry point for rendering a structured tool result as a typed artifact.
//
// Given a toolCall { tool, output, render_hint }, parse the JSON output and
// dispatch to the registered renderer. Any failure — malformed JSON, an
// unknown hint, or a renderer that bails — falls back to a collapsible raw
// JSON view so nothing ever regresses to a blank or a thrown error.
export default function ToolResultArtifact({ toolCall }) {
  const { output, render_hint, tool } = toolCall || {};

  let parsed = null;
  let parseError = false;
  try {
    parsed = typeof output === 'string' ? JSON.parse(output) : output;
  } catch {
    parseError = true;
  }

  const Renderer = render_hint ? artifactRegistry[render_hint] : null;

  // Each renderer normalizes defensively (missing/odd shapes degrade to an
  // empty-state message), so a parseable result with a known hint is safe to
  // render directly. Parse failures and unknown hints take the raw fallback.
  if (!parseError && Renderer && parsed != null) {
    return (
      <div className="rounded-lg border border-border/60 bg-card/40 p-3">
        <Renderer data={parsed} />
      </div>
    );
  }

  return (
    <details className="rounded-lg border border-border/60 bg-muted/40 px-3 py-2 text-xs">
      <summary className="cursor-pointer select-none font-mono text-muted-foreground">
        {tool || 'tool'} result
      </summary>
      <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] text-foreground/80">
        {typeof output === 'string' ? output : JSON.stringify(output, null, 2)}
      </pre>
    </details>
  );
}

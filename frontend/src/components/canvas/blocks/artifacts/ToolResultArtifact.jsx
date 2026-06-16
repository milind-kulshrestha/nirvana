import { Component, useState } from 'react';
import artifactRegistry from './artifactRegistry';

// Collapsible raw-JSON fallback — the path taken whenever a typed renderer is
// absent, the output can't be parsed, or the tool returned an error envelope.
// Guarantees the existing raw-output behavior never regresses.
function RawFallback({ output }) {
  const [open, setOpen] = useState(false);
  const text =
    typeof output === 'string' ? output : JSON.stringify(output, null, 2);
  return (
    <div className="rounded-md border border-border bg-muted/40">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full text-left px-3 py-1.5 text-[11px] font-mono text-muted-foreground hover:text-foreground transition-colors"
      >
        {open ? '▾' : '▸'} raw output
      </button>
      {open && (
        <pre className="px-3 pb-2 text-[11px] font-mono text-muted-foreground whitespace-pre-wrap break-all max-h-80 overflow-auto">
          {text}
        </pre>
      )}
    </div>
  );
}

// Catches render-time throws in a typed renderer and degrades to the raw fallback,
// so a malformed-but-parseable payload can never crash the canvas.
class ArtifactBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) return <RawFallback output={this.props.output} />;
    return this.props.children;
  }
}

export default function ToolResultArtifact({ toolCall }) {
  const { render_hint: renderHint, output } = toolCall || {};
  const Renderer = renderHint ? artifactRegistry[renderHint] : null;

  let parsed = null;
  let parseFailed = false;
  try {
    parsed = typeof output === 'string' ? JSON.parse(output) : output;
  } catch {
    parseFailed = true;
  }

  const isErrorEnvelope = Boolean(parsed?.meta?.error);

  if (!Renderer || parseFailed || parsed == null || isErrorEnvelope) {
    return <RawFallback output={output} />;
  }

  return (
    <ArtifactBoundary output={output}>
      <Renderer data={parsed} toolCall={toolCall} />
    </ArtifactBoundary>
  );
}

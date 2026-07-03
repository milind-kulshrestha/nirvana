import ExecArtifact from './ExecArtifact';
import ErrorBoundary from '@/components/blocks/ErrorBoundary';

// Renders every artifact an execute_python run produced as its own canvas block
// (issue #92). The tool's ToolResult.output carries an `artifacts` manifest; we
// dispatch each entry to ExecArtifact on its per-file render_hint. Emits nothing
// when the run wrote no artifacts.
export default function ExecArtifacts({ toolCall }) {
  const { output } = toolCall || {};

  let parsed = output;
  if (typeof output === 'string') {
    try {
      parsed = JSON.parse(output);
    } catch {
      return null;
    }
  }

  const artifacts = parsed?.artifacts;
  if (!Array.isArray(artifacts) || artifacts.length === 0) return null;

  return (
    <div className="space-y-1">
      {artifacts.map((artifact, i) => (
        <ErrorBoundary key={`${artifact.name}-${i}`} fallback={null}>
          <ExecArtifact artifact={artifact} />
        </ErrorBoundary>
      ))}
    </div>
  );
}

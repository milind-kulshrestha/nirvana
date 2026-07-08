import { Suspense } from 'react';
import artifactRegistry from './artifactRegistry';
import RawCollapsible from '@/components/blocks/RawCollapsible';
import ErrorBoundary from '@/components/blocks/ErrorBoundary';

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

  // Raw fallback whenever a typed renderer is absent, the output can't be
  // parsed, or the tool returned an error envelope.
  if (!Renderer || parseFailed || parsed == null || isErrorEnvelope) {
    return <RawCollapsible value={output} />;
  }

  return (
    <ErrorBoundary fallback={<RawCollapsible value={output} />}>
      <Suspense fallback={<RawCollapsible value={output} />}>
        <Renderer data={parsed} toolCall={toolCall} />
      </Suspense>
    </ErrorBoundary>
  );
}

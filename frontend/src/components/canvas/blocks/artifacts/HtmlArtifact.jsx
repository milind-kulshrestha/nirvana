// Renders an execute_python HTML artifact (issue #96) as an interactive iframe.
//
// Security boundary for LLM-generated markup: sandbox="allow-scripts" WITHOUT
// allow-same-origin. Scripts run — so a self-contained Plotly/D3/Vega document
// is actually interactive — but in an opaque origin with no access to the app's
// cookies, DOM, or API. This is the whole point of the HTML escape hatch and is
// asserted by the tests; do not add allow-same-origin.
//
// Source selection: small inline content renders via `srcDoc` for a synchronous,
// offline-safe paint. When the content is truncated (the 64KB inline cap,
// `_ARTIFACT_CONTENT_CAP` in backend/app/lib/agent/code_execution.py) or absent
// (large/multi-MB self-contained charts), the whole file is fetched from the
// artifact serving route via `src` instead — a clipped HTML string is never
// rendered as a document.
export default function HtmlArtifact({ artifact }) {
  if (!artifact) return null;
  const { name, url, content, content_truncated: truncated } = artifact;

  const inline = content != null && !truncated;
  if (!inline && !url) return null; // nothing renderable

  // Generous default height, user-resizable by dragging the bottom edge. No
  // postMessage auto-height in this pass (out of scope for #96).
  const frameClass =
    'w-full h-[28rem] resize-y overflow-auto rounded border border-border bg-white';

  if (inline) {
    return (
      <iframe title={name} sandbox="allow-scripts" srcDoc={content} className={frameClass} />
    );
  }
  return <iframe title={name} sandbox="allow-scripts" src={url} className={frameClass} />;
}

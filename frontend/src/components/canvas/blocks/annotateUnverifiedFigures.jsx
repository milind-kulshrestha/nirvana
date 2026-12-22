import { Children, cloneElement, isValidElement } from 'react';

function escapeRegex(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Build a regex matching any of the given figure strings (e.g. "$14.18", "31.3%", "2.5x")
 * with numeric/word boundary guards so "5%" doesn't match inside "15%" and "$1" doesn't
 * match inside "$100".
 */
function buildFigureRegex(items) {
  if (!items || items.length === 0) return null;
  const unique = [...new Set(items.map((item) => item.raw).filter(Boolean))];
  if (unique.length === 0) return null;
  // Longest first so "$1,054.50" matches before "$1,054" or "$1"
  unique.sort((a, b) => b.length - a.length);
  const pattern = unique.map(escapeRegex).join('|');
  // Avoid matching in the middle of a larger number or identifier
  return new RegExp(`(?<![\\d.,A-Za-z])(${pattern})(?![\\d.,A-Za-z%])`, 'g');
}

function annotateText(text, regex, metaByRaw) {
  if (!text || typeof text !== 'string') return text;
  regex.lastIndex = 0;
  const parts = [];
  let lastIndex = 0;
  let match;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const raw = match[1];
    const info = metaByRaw.get(raw);
    if (info?.kind === 'stale') {
      const asOfNote = info.as_of ? ` (as of ${info.as_of})` : '';
      parts.push(
        <span
          key={`fig-${key++}`}
          data-provenance="stale"
          title={`Quote may be stale${asOfNote}`}
          className="border-b border-dotted border-muted-foreground/70 cursor-help"
        >
          {raw}
          <sup
            className="ml-0.5 text-[9px] font-mono text-muted-foreground select-none"
            aria-label="stale figure"
          >
            ~
          </sup>
        </span>
      );
    } else {
      parts.push(
        <span
          key={`fig-${key++}`}
          data-provenance="unverified"
          title="Not from a tool result — estimated or recalled by the model"
          className="border-b border-dotted border-warning/80 cursor-help"
        >
          {raw}
          <sup
            className="ml-0.5 text-[9px] font-mono font-semibold text-warning select-none"
            aria-label="not from tool result"
          >
            ?
          </sup>
        </span>
      );
    }
    lastIndex = regex.lastIndex;
  }

  if (parts.length === 0) return text;
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

function walkChildren(children, regex, metaByRaw) {
  return Children.map(children, (child) => {
    if (typeof child === 'string') {
      return annotateText(child, regex, metaByRaw);
    }
    if (isValidElement(child)) {
      // Never mutate code blocks or inline code
      if (child.type === 'code' || child.type === 'pre') {
        return child;
      }
      if (child.props && child.props.children != null) {
        return cloneElement(child, {
          ...child.props,
          children: walkChildren(child.props.children, regex, metaByRaw),
        });
      }
    }
    return child;
  });
}

/**
 * Returns ReactMarkdown `components` overrides that tag unverified/stale figures
 * inline without altering markdown structure or withholding any prose.
 */
export function buildProvenanceMarkdownComponents(verifierDisclosure) {
  if (!verifierDisclosure || verifierDisclosure.repaired) return undefined;
  const unverified = verifierDisclosure.unverified || [];
  const stale = verifierDisclosure.stale || [];
  if (unverified.length === 0 && stale.length === 0) return undefined;

  const metaByRaw = new Map();
  for (const item of stale) {
    if (item?.raw) metaByRaw.set(item.raw, { kind: 'stale', as_of: item.as_of });
  }
  for (const item of unverified) {
    if (item?.raw) metaByRaw.set(item.raw, { kind: 'unverified' });
  }

  const regex = buildFigureRegex([...unverified, ...stale]);
  if (!regex) return undefined;

  const wrap = (Tag) =>
    function ProvenanceAnnotated({ children, ...props }) {
      return <Tag {...props}>{walkChildren(children, regex, metaByRaw)}</Tag>;
    };

  return {
    p: wrap('p'),
    li: wrap('li'),
    td: wrap('td'),
    th: wrap('th'),
    blockquote: wrap('blockquote'),
  };
}

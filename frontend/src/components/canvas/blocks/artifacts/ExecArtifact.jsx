import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from '@/components/ui/table';
import { Download } from 'lucide-react';
import HtmlArtifact from './HtmlArtifact';

// Renders a single execute_python artifact (issue #92). The backend manifest
// gives each file a `render_hint` (image | table | markdown | json | html |
// text), a fetch `url`, and — for small text files — inline `content` so the
// canvas renders synchronously. Binary tables (parquet) and any missing content
// degrade to a download link, never to nothing.

// Minimal CSV parser: handles double-quoted fields with embedded commas,
// newlines and escaped quotes. Good enough for agent-authored result tables.
function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          quoted = false;
        }
      } else {
        field += c;
      }
    } else if (c === '"') {
      quoted = true;
    } else if (c === ',') {
      row.push(field);
      field = '';
    } else if (c === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else if (c !== '\r') {
      field += c;
    }
  }
  if (field.length || row.length) {
    row.push(field);
    rows.push(row);
  }
  return rows.filter((r) => !(r.length === 1 && r[0] === ''));
}

function ArtifactFrame({ artifact, children }) {
  return (
    <figure className="my-2 rounded-md border border-border bg-card/60 overflow-hidden">
      <figcaption className="flex items-center justify-between px-3 py-1.5 border-b border-border text-[11px] text-muted-foreground">
        <span className="font-mono truncate">{artifact.name}</span>
        <a
          href={artifact.url}
          download={artifact.name}
          className="inline-flex items-center gap-1 hover:text-foreground transition-colors"
          title="Download"
        >
          <Download className="h-3 w-3" />
        </a>
      </figcaption>
      <div className="p-3">{children}</div>
    </figure>
  );
}

function CsvTable({ content }) {
  const rows = parseCsv(content);
  if (!rows.length) {
    return <div className="text-xs text-muted-foreground italic">Empty table.</div>;
  }
  const [header, ...body] = rows;
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            {header.map((col, i) => (
              <TableHead
                key={i}
                className="text-xs font-medium text-muted-foreground whitespace-nowrap"
              >
                {col}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {body.map((r, ri) => (
            <TableRow key={ri}>
              {header.map((_, ci) => (
                <TableCell
                  key={ci}
                  className="text-xs text-foreground whitespace-nowrap tabular-nums"
                >
                  {r[ci] ?? ''}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function DownloadLink({ artifact }) {
  return (
    <a
      href={artifact.url}
      download={artifact.name}
      className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
    >
      <Download className="h-3 w-3" /> {artifact.name}
    </a>
  );
}

export default function ExecArtifact({ artifact }) {
  if (!artifact || !artifact.name) return null;
  const { render_hint: hint, content, url } = artifact;

  // Images always render straight from the serving endpoint.
  if (hint === 'image') {
    return (
      <ArtifactFrame artifact={artifact}>
        <img
          src={url}
          alt={artifact.name}
          className="max-w-full h-auto rounded border border-border"
        />
      </ArtifactFrame>
    );
  }

  // HTML artifacts route to a dedicated interactive frame (issue #96). It owns
  // the src-vs-srcDoc decision, so it must run before the content==null
  // fallback below: truncated or absent inline content is fetched whole via
  // `src` rather than degrading to a download link.
  if (hint === 'html') {
    return (
      <ArtifactFrame artifact={artifact}>
        <HtmlArtifact artifact={artifact} />
      </ArtifactFrame>
    );
  }

  // Everything else needs inline text content; without it (binary parquet,
  // oversized files) fall back to a download link.
  if (content == null) {
    return (
      <ArtifactFrame artifact={artifact}>
        <DownloadLink artifact={artifact} />
      </ArtifactFrame>
    );
  }

  let inner;
  if (hint === 'table') {
    inner = <CsvTable content={content} />;
  } else if (hint === 'markdown') {
    inner = (
      <div className="prose prose-sm max-w-none prose-headings:text-foreground prose-p:text-foreground prose-strong:text-foreground prose-li:text-foreground prose-code:text-primary prose-code:bg-muted prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-xs">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
      </div>
    );
  } else {
    // json + text: verbatim monospace.
    inner = (
      <pre className="text-[11px] font-mono text-foreground whitespace-pre-wrap break-all max-h-96 overflow-auto">
        {content}
      </pre>
    );
  }

  return <ArtifactFrame artifact={artifact}>{inner}</ArtifactFrame>;
}

import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from '@/components/ui/table';
import { formatValue } from '@/components/blocks/formatNumber';

// Normalize the three table-shaped tool outputs to { columns, rows, meta }:
//   - stocks(sql): flat { columns: string[], rows: object[] }
//   - get_portfolio: envelope { data: { positions: object[] }, meta }
//   - watchlist(items): envelope { data: object[], meta }
function normalize(data) {
  // Flat stocks(sql) result.
  if (Array.isArray(data?.columns) && Array.isArray(data?.rows)) {
    return { columns: data.columns, rows: data.rows, meta: null };
  }

  const inner = data?.data;
  let rows = [];
  if (Array.isArray(inner)) {
    rows = inner; // watchlist items (list envelope)
  } else if (inner && Array.isArray(inner.positions)) {
    rows = inner.positions; // portfolio (nested under data)
  }
  const columns = rows.length ? Object.keys(rows[0]) : [];
  return { columns, rows, meta: data?.meta ?? null };
}

export default function TableArtifact({ data }) {
  const { columns, rows, meta } = normalize(data);

  if (!rows.length || !columns.length) {
    return <div className="text-xs text-muted-foreground italic py-2">No rows.</div>;
  }

  return (
    <div className="surface-card rounded-xl overflow-x-auto">
      <Table>
        <TableHeader className="bg-surface-1/70">
          <TableRow className="border-border/70 hover:bg-transparent">
            {columns.map((col) => (
              <TableHead
                key={col}
                className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground whitespace-nowrap h-9"
              >
                {col}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, i) => (
            <TableRow key={i} className="border-border/50 hover:bg-accent/40 transition-colors">
              {columns.map((col) => (
                <TableCell
                  key={col}
                  className="text-xs font-mono text-foreground whitespace-nowrap tabular-nums py-2.5"
                >
                  {formatValue(row[col])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {meta && (
        <div className="flex items-center gap-2 px-3.5 py-2 font-mono text-[10px] text-muted-foreground border-t border-border/70 bg-surface-1/40">
          {meta.is_stale && <span className="text-warning font-semibold uppercase">stale</span>}
          {meta.source && <span>{meta.source}</span>}
          {meta.as_of && <span>· as of {meta.as_of}</span>}
        </div>
      )}
    </div>
  );
}

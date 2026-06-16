import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from '@/components/ui/table';

// Normalize the three table-shaped tool outputs to { columns, rows, meta }:
//   - query_market_data: flat { columns: string[], rows: object[] }
//   - get_portfolio_positions: envelope { data: { positions: object[] }, meta }
//   - get_watchlist_items: envelope { data: object[], meta }
function normalize(data) {
  // Flat query_market_data result.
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

function formatCell(value) {
  if (value == null) return '—';
  if (typeof value === 'number') {
    return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export default function TableArtifact({ data }) {
  const { columns, rows, meta } = normalize(data);

  if (!rows.length || !columns.length) {
    return <div className="text-xs text-muted-foreground italic py-2">No rows.</div>;
  }

  return (
    <div className="rounded-md border border-border bg-card overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            {columns.map((col) => (
              <TableHead key={col} className="text-xs font-medium text-muted-foreground whitespace-nowrap">
                {col}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, i) => (
            <TableRow key={i}>
              {columns.map((col) => (
                <TableCell key={col} className="text-xs text-foreground whitespace-nowrap tabular-nums">
                  {formatCell(row[col])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {meta && (
        <div className="flex items-center gap-2 px-3 py-1.5 text-[10px] text-muted-foreground border-t border-border">
          {meta.is_stale && <span className="text-warning">stale</span>}
          {meta.source && <span>{meta.source}</span>}
          {meta.as_of && <span>· as of {meta.as_of}</span>}
        </div>
      )}
    </div>
  );
}

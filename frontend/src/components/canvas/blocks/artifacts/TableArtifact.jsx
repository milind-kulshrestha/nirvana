import {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
} from '@/components/ui/table';

// Normalize the (non-uniform) structured tool shapes into { columns, rows }.
//   query_market_data    → { columns: [...], rows: [{...}], truncated }
//   get_portfolio_positions → { positions: [{...}], message? }
//   get_watchlist_items  → { data: [{...}], meta }   (envelope)
function normalize(data) {
  if (Array.isArray(data?.columns) && Array.isArray(data?.rows)) {
    return { columns: data.columns, rows: data.rows, truncated: data.truncated };
  }
  if (Array.isArray(data?.positions)) {
    const rows = data.positions;
    return {
      columns: rows.length ? Object.keys(rows[0]) : [],
      rows,
      message: data.message,
    };
  }
  if (Array.isArray(data?.data)) {
    const rows = data.data;
    return {
      columns: rows.length ? Object.keys(rows[0]) : [],
      rows,
      meta: data.meta,
    };
  }
  if (Array.isArray(data)) {
    return { columns: data.length ? Object.keys(data[0]) : [], rows: data };
  }
  return { columns: [], rows: [] };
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
  const { columns, rows, meta, message, truncated } = normalize(data);

  if (!rows.length) {
    return (
      <div className="text-xs text-muted-foreground">{message || 'No rows returned.'}</div>
    );
  }

  return (
    <div className="space-y-1.5">
      <Table>
        <TableHeader>
          <TableRow>
            {columns.map((col) => (
              <TableHead key={col} className="whitespace-nowrap text-xs">{col}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, i) => (
            <TableRow key={i}>
              {columns.map((col) => (
                <TableCell key={col} className="whitespace-nowrap text-xs tabular-nums">
                  {formatCell(row?.[col])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>

      {truncated && (
        <div className="text-[10px] text-muted-foreground">Showing first {rows.length} rows (truncated).</div>
      )}

      {meta && (meta.source || meta.as_of) && (
        <div className="flex items-center gap-2 text-[10px] text-muted-foreground/80">
          {meta.source && <span>source: {meta.source}</span>}
          {meta.as_of && <span>as of {new Date(meta.as_of).toLocaleString()}</span>}
          {meta.is_stale && <span className="text-warning">stale</span>}
        </div>
      )}
    </div>
  );
}

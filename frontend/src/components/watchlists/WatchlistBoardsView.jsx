import { Plus, Pencil, Trash2, ArrowUpRight, TrendingUp, TrendingDown } from 'lucide-react';
import Sparkline from './Sparkline';

function fmtPrice(n) {
  if (n == null) return '—';
  return '$' + n.toFixed(2);
}
function fmtPct(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
}

function agg(stocks) {
  if (!stocks?.length) return { day: 0, above: 0, gainers: 0, top: null, bottom: null };
  let day = 0;
  let above = 0;
  let gainers = 0;
  let top = stocks[0];
  let bottom = stocks[0];
  stocks.forEach((s) => {
    const cp = s.quote?.change_percent ?? 0;
    day += cp;
    if (cp > 0) gainers++;
    if (s.ma_200 && s.quote?.price > s.ma_200) above++;
    if (cp > (top.quote?.change_percent ?? -Infinity)) top = s;
    if (cp < (bottom.quote?.change_percent ?? Infinity)) bottom = s;
  });
  return { day: day / stocks.length, above, gainers, top, bottom };
}

/**
 * Bento Boards overview — lets users scan every watchlist side-by-side
 * and jump any ticker straight into the Split-Pane Command Deck Inspector.
 */
export default function WatchlistBoardsView({
  watchlists,
  stocksMap,
  loadingMap,
  onInspectStock,
  onOpenWatchlist,
  onAddStock,
  onRenameWatchlist,
  onDeleteWatchlist,
  onCreateWatchlist,
}) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5 items-start">
      {watchlists.map((wl) => {
        const stocks = stocksMap[wl.id] ?? [];
        const isLoading = loadingMap[wl.id];
        const a = agg(stocks);
        const sorted = [...stocks].sort(
          (x, y) => (y.quote?.change_percent ?? 0) - (x.quote?.change_percent ?? 0)
        );
        const shown = sorted.slice(0, 5);
        const hidden = sorted.length - shown.length;
        const greenPct = stocks.length ? (a.gainers / stocks.length) * 100 : 0;

        return (
          <div
            key={wl.id}
            className="surface-card rounded-xl overflow-hidden flex flex-col group/card transition-all duration-fast hover:border-primary/35"
          >
            {/* Card header */}
            <div className="px-4 pt-3.5 pb-2.5 border-b border-border/75 bg-surface/40">
              <div className="flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onOpenWatchlist(wl.id)}
                  className="text-left min-w-0 flex-1 group/title"
                >
                  <div className="flex items-center gap-2">
                    <h3 className="text-[14px] font-semibold tracking-tight text-foreground group-hover/title:text-primary transition-colors truncate">
                      {wl.name}
                    </h3>
                    {stocks.length > 0 && (
                      <span
                        className={`inline-flex items-center gap-0.5 text-[10.5px] px-1.5 py-0.5 rounded-md font-mono font-semibold tabular-nums ${
                          a.day >= 0
                            ? 'bg-success/15 text-success'
                            : 'bg-destructive/15 text-destructive'
                        }`}
                      >
                        {a.day >= 0 ? <TrendingUp className="h-2.5 w-2.5" /> : <TrendingDown className="h-2.5 w-2.5" />}
                        {fmtPct(a.day)}
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-muted-foreground mt-1 flex items-center gap-1.5 font-mono tabular-nums">
                    <span>
                      {stocks.length > 0
                        ? `${stocks.length} stock${stocks.length !== 1 ? 's' : ''}`
                        : isLoading
                          ? 'Loading…'
                          : 'Empty'}
                    </span>
                    {stocks.length > 0 && (
                      <>
                        <span className="opacity-40">·</span>
                        <span>{a.above}/{stocks.length} &gt; MA200</span>
                      </>
                    )}
                  </div>
                </button>

                {/* Always-reachable subtle action buttons */}
                <div className="flex items-center gap-0.5 opacity-70 group-hover/card:opacity-100 transition-opacity">
                  <button
                    type="button"
                    onClick={() => onAddStock(wl.id)}
                    title="Add ticker"
                    className="h-7 w-7 rounded-md flex items-center justify-center text-muted-foreground hover:text-primary hover:bg-primary/10 transition-colors"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onRenameWatchlist(wl)}
                    title="Rename watchlist"
                    className="h-7 w-7 rounded-md flex items-center justify-center text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteWatchlist(wl)}
                    title="Delete watchlist"
                    className="h-7 w-7 rounded-md flex items-center justify-center text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </div>

              {/* Micro breadth bar */}
              {stocks.length > 0 && (
                <div className="mt-2.5 h-1 w-full rounded-full bg-muted overflow-hidden flex">
                  <div className="h-full bg-success/85" style={{ width: `${greenPct}%` }} />
                  <div className="h-full bg-destructive/75" style={{ width: `${100 - greenPct}%` }} />
                </div>
              )}
            </div>

            {/* Rows */}
            {stocks.length === 0 ? (
              <div className="py-8 px-4 flex flex-col items-center justify-center gap-2 text-center">
                <span className="text-xs text-muted-foreground">No tickers tracked yet</span>
                <button
                  type="button"
                  onClick={() => onAddStock(wl.id)}
                  className="h-7 px-3 rounded-lg text-[11.5px] font-medium bg-primary/15 text-primary ring-1 ring-inset ring-primary/25 hover:bg-primary/25 transition-colors"
                >
                  + Add first ticker
                </button>
              </div>
            ) : (
              <div className="divide-y divide-border/50">
                {shown.map((s) => {
                  const cp = s.quote?.change_percent ?? 0;
                  const up = cp >= 0;
                  return (
                    <button
                      type="button"
                      key={s.symbol}
                      onClick={() => onInspectStock(wl.id, s)}
                      className="w-full px-4 py-2 grid grid-cols-[minmax(0,1.3fr)_64px_minmax(0,1fr)_64px] items-center gap-2 hover:bg-accent/60 transition-colors text-left"
                    >
                      <div className="min-w-0">
                        <div className="font-mono text-[12.5px] font-bold text-foreground truncate">
                          {s.symbol}
                        </div>
                        {s.name && (
                          <div className="text-[10.5px] text-muted-foreground truncate">
                            {s.name}
                          </div>
                        )}
                      </div>
                      <div className="flex justify-center">
                        <Sparkline points={s.spark} dir={cp} w={58} h={20} showDot={false} />
                      </div>
                      <div className="text-right font-mono text-[12px] font-semibold tabular-nums text-foreground">
                        {fmtPrice(s.quote?.price)}
                      </div>
                      <div className="flex justify-end">
                        <span
                          className={`px-1.5 py-0.5 rounded-md font-mono text-[10.5px] font-semibold tabular-nums ${
                            up
                              ? 'bg-success/15 text-success'
                              : 'bg-destructive/15 text-destructive'
                          }`}
                        >
                          {fmtPct(cp)}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {/* Footer */}
            {stocks.length > 0 && (
              <div className="px-4 py-2 border-t border-border/70 bg-surface/35 flex items-center justify-between text-[11px] text-muted-foreground">
                <span className="font-mono tabular-nums">
                  {hidden > 0 ? `+${hidden} more tickers` : `All ${stocks.length} shown`}
                </span>
                <button
                  type="button"
                  onClick={() => onOpenWatchlist(wl.id)}
                  className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                >
                  Open in Deck
                  <ArrowUpRight className="h-3 w-3" />
                </button>
              </div>
            )}
          </div>
        );
      })}

      {/* Create New Watchlist Bento Tile */}
      <button
        type="button"
        onClick={onCreateWatchlist}
        className="rounded-xl border border-dashed border-border hover:border-primary/60 bg-surface/30 hover:bg-primary/[0.04] p-8 flex flex-col items-center justify-center gap-2 text-muted-foreground hover:text-primary transition-all min-h-[180px]"
      >
        <div className="h-9 w-9 rounded-xl bg-secondary/80 flex items-center justify-center">
          <Plus className="h-4 w-4" />
        </div>
        <span className="text-xs font-semibold">New Watchlist</span>
        <span className="text-[11px] text-muted-foreground">
          Group by theme, sector, or conviction
        </span>
      </button>
    </div>
  );
}

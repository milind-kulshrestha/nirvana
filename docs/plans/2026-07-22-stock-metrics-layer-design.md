# Derived stock-metrics layer — design

_2026-07-22 · design session (brainstorming). Decisions locked; anchors are `path:line` at time of writing._

_Tracking: epic #188 → #189 (compute engine) · #190 (get_stock_metrics + technicals) · #191 (typed table, deferred)._

## Problem

The agent has no first-class access to per-stock performance, risk/technical,
or fundamental metrics — it either writes ad-hoc SQL via `query_market_data` or
gets only price + MA-200 via `get_quote`. Goal: persist computed metrics so they
aren't recomputed every turn, refresh them on a sensible cadence, and expose them
to the agent as fixed-shape tools rather than raw SQL.

## Reframe — most of this already exists

Grounding the brief against the code changed the scope materially. This is **not
greenfield**:

| Assumed missing | Actually in-repo |
|---|---|
| Persisted returns | `market_data.get_performance()` (`market_data.py:244`) computes multi-period returns (`yfinance.py:213`) and **JSON-caches** them in `quotes_cache` keyed `{SYM}:performance` w/ TTL. `get_fundamentals`/`get_earnings` same pattern. |
| Any typed metrics table | `etf_snapshot` (`market_cache.py:80`) is a typed materialized-metrics table with a `built_at` freshness stamp — the template for `stock_metrics`. |
| Technicals compute | `etf_engine.calculate_sma`/`calculate_atr` (`etf_engine.py:101,115`) exist for ETFs but are **module-private to `etf_engine`** and take Title-case yfinance frames (`High/Low/Close`), not the lowercase `daily_prices` schema. Single-stock has MA-200 only. → extract to a shared compute engine. |
| Scheduler pre-warm | `daily_snapshot` 6PM ET (`scheduler.py:81,463`) already loops watchlist symbols → warms `daily_prices`. |
| Schema-evolution story | Additive `ALTER TABLE ADD COLUMN` in `_init_tables` + `cache_meta.schema_version` gate (`market_cache.py:100,166-189`). No Alembic needed for DuckDB. |

Genuinely new work: (a) single-stock technicals (vol/RSI/ATR/drawdown), (b)
compose existing metric fns into one agent tool + drop the dead
`get_financial_ratios` placeholder (`builtin_tools.py:173`), (c) a typed
`stock_metrics` table + materialization *only if* cross-sectional ranking is
needed.

## Decisions

1. **Materialization — hybrid.** Per-symbol → JSON blob in `quotes_cache`
   (`{SYM}:technicals`), reusing the `get_performance` pattern; cross-sectional →
   typed `stock_metrics` table modeled on `etf_snapshot`. Not DuckDB views (they
   recompute on read); not JSON for the cross-section (blobs can't `ORDER BY`).
2. **Cadence — hybrid.** P1 on-demand + TTL (no scheduler change); P2 appends
   `upsert_metrics(symbol)` to the existing `daily_snapshot` watchlist loop.
3. **Tool surface — one composite `get_stock_metrics(symbol, sections?)`**,
   composed like `handle_get_quote` (`builtin_tools.py:65`). Fixed shape
   `{performance, technicals, valuation}`; optional `sections` to trim.
4. **Watchlist rollups — on-the-fly**, via `query_market_data` over
   `stock_metrics`. No persisted rollup table (materialized view of a
   materialized table = double staleness for a cheap aggregate).
5. **Schema evolution — additive `ALTER TABLE ADD COLUMN` + `cache_meta` version
   gate.** New metric = one nullable column; old rows read `NULL` until re-materialized.
6. **Dedicated compute engine — `app/lib/compute.py`, pandas-based.** A shared,
   pure indicator/metric module (no I/O). Public API is **sequence-in / float-out**
   (`sma(closes, p)`, `atr(highs, lows, closes, p)`, `rsi(closes, p)`,
   `annualized_vol(closes, w)`, `pct_from(v, ref)`) — pandas is an internal impl
   detail; callers never import it. Consolidates the private `etf_engine` calcs
   (`etf_engine.py:101-123`) and is the home for future metrics. Sequence contract
   sidesteps the Title-case vs `daily_prices`-lowercase column mismatch.
   `etf_engine` re-points its six call sites (`:128-264`).
   - **No new dependency** — pandas 3.0.3 is already installed and already the
     substrate for these calcs, so the extraction is a *move*, not a rewrite;
     numerics are the identical pandas `rolling`/`ewm` math.
   - The public signature changes frame-in → sequence-in, so `test_compute.py`
     pins exact SMA/EMA/ATR/RSI values on a fixed series to prove the new API
     returns what the old frame API did. (Existing `test_etf_engine.py` is
     shape/sign-only — `:37` asserts just `atr > 0` — so it can't do this alone.)

## Phasing

### Child #1 (foundation, build now) — extract `app/lib/compute.py`
- Move `etf_engine`'s pure pandas calcs into `compute.py` behind the sequence API
  (decision 6): `sma`, `ema`, `atr`, plus the ETF-specific `abc_rating` / `rrs`.
  Identical pandas math — a move, not a rewrite. **No new dependency.**
- Re-point `etf_engine`'s six call sites (`etf_engine.py:128-264`) to `compute.*`.
- **Behavior-preserving** — same pandas `rolling`/`ewm` calls, only the input
  contract changes (frame → sequence). Add `test_compute.py` pinning exact
  SMA/EMA/ATR/RSI values on a fixed series (existing `test_etf_engine.py:21-72`
  is shape/sign-only and can't guard the numbers).
- **Acceptance:** `test_etf_engine.py` green unchanged; `etf_engine` imports the
  calcs from `compute`, defines none itself; `test_compute.py` pins exact
  SMA/EMA/ATR/RSI values on a known series.

### Child #2 (P1 feature, build after #1) — composite tool + stock technicals
- `market_data.get_technicals(symbol)`: `vol_30d` (annualized stdev of daily log
  returns), `rsi_14`, `atr_pct`, `dist_ma200`, `high_52w_pct` — computed from
  `daily_prices` rows via `compute.*`. JSON-cached `{SYM}:technicals` w/ TTL.
- `handle_get_stock_metrics(symbol, sections?)` → `{performance, technicals,
  valuation}` composite envelope. Meta inherits the performance envelope's provenance.
- Delete dead `get_financial_ratios` (`builtin_tools.py:173`).
- **Acceptance:** one tool call returns all three sections for a symbol;
  second call within TTL hits cache (no recompute); RSI/vol match a known series;
  `sections=["technicals"]` trims the payload; no agent tool `get_financial_ratios` remains.

### Child #3 (P2, file, defer until #2 proves the shape) — typed table + materialization + rollups
- `stock_metrics` table: `(symbol, date, return_1d/1w/1m/3m/ytd/1y, vol_30d,
  rsi_14, atr_pct, dist_ma200, built_at)`, PK `(symbol, date)`; created in
  `_init_tables`.
- Materialization step appended to `daily_snapshot` (6PM ET) over watchlist symbols,
  computing rows via `compute.*`.
- Cross-sectional access via existing `query_market_data`; add a narrow
  `rank`/`screen` tool only if the agent struggles with SQL.
- **Acceptance:** after a snapshot, `SELECT ... ORDER BY return_1w DESC` ranks
  the watchlist; adding a new metric column doesn't break existing rows.

## TDD notes
Technicals math against a fixed close series (deterministic RSI/vol/ATR); composite
envelope shape + `sections` trimming; TTL cache-hit path. Backend: pytest + SQLite/DuckDB.

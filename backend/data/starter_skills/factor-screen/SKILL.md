---
name: Factor screen
description: Rank a universe of symbols cross-sectionally by quantitative factors (momentum, trend, volatility, liquidity) using the local data cache and Python. Use when the user asks to "screen", "rank", or "find the strongest/weakest" names.
---

## The one thing to get right

**The local cache is not the market.** `stocks(operation="sql")` and `nirvana_data.history` only know symbols this app has already fetched — watchlists, portfolio, or explicitly pulled symbols. A screen runs over *the user's universe*, not "all stocks". Say this up front; for market-wide discovery, `web_search` or a watchlist expansion comes first.

If the user is asking to **backtest a factor over time** (rather than rank today's cross-section), load the `empirical-research` skill instead.

## Workflow

### 1. Define & warm the universe

- Default: every symbol across `watchlist(operation="list")` + `watchlist(operation="items")`, plus `get_portfolio` holdings.
- Or the user names a list ("screen my Semis list" or a custom ticker set).
- Warm history cleanly in batches using `stocks(operation="history", symbols=[...], months=14, interval="1d", adjusted=true)` (up to 15 symbols per call) so classic 12-1 total-return momentum and MA200 are genuinely computable. Name any symbol that returned empty or short history.

### 2. Compute factors in `execute_python`

Load the stored history handle via `nirvana_data.result("rN")` (or `nirvana_data.history(symbol)` for cached daily OHLCV). Never average raw metrics with different units — compute percentile/z-score ranks per factor before compositing:

- **Momentum**: classic **12-1** total-return momentum (12M return excluding most recent 1M) when >= 13 months of `adjusted=true` closes exist; otherwise trailing 3M / 6M return (label explicitly).
- **Trend**: `%` distance from MA200 (or MA50 if history is shorter — label which).
- **Volatility**: annualized stdev of daily log returns (lower vol ranks higher unless user wants high-beta); flag extreme outliers.
- **Liquidity sanity**: 20-day average dollar volume — flag thinly traded names as a caveat, not a clean pick.

### 3. Present the ranking

- One clean table: symbol, each factor value, factor ranks, and composite rank, plus an optional chart artifact (e.g. momentum vs. volatility scatter).
- Name the losers too; showing only winners hides the relative distribution.
- State the exact data window, universe size (`N`), and whether prices are total-return adjusted: e.g. "based on 14 months of adjusted daily closes through {date}, `N = 18`."

### 4. Persist if worth repeating

- `save_script(slug, code, description)` turns the screen into a named, re-runnable tool (parametrize symbols via `params`). Offer this when the user will plausibly re-run it.
- For a durable dashboard of the results, hand off to the `view-authoring` skill.

## What to avoid

- Screening 3 symbols and calling it a factor ranking — below ~8 names, just compare them directly.
- Presenting a current cross-sectional rank as proof of future outperformance.
- Letting one symbol's missing data silently shrink the universe without naming it.

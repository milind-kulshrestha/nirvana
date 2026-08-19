---
name: Factor screen
description: Rank a universe of symbols by quantitative factors (momentum, trend, volatility) using the local data cache and Python. Use when the user asks to "screen", "rank", or "find the strongest/weakest" names.
---

## The one thing to get right

**The local cache is not the market.** `stocks(operation="sql")` and
`nirvana_data.history` only know symbols this app has already fetched —
watchlists, portfolio, ETF dashboard. A screen runs over *the user's
universe*, not "all stocks". Say this up front; for market-wide discovery,
`web_search` or a watchlist expansion comes first.

## Workflow

### 1. Define the universe

- Default: every symbol across `watchlist(operation="list")` +
  `watchlist(operation="items")`, plus `get_portfolio` holdings.
- Or the user names one ("screen my Semis list").
- Warm the cache: any symbol without history needs one
  `stocks(operation="history")` call before it can be screened. Skip symbols
  that still return empty, and
  name them in the output.

### 2. Compute factors

Quick SQL cut — `stocks(operation="sql")` over `daily_prices (symbol, date, open,
high, low, close, volume)`:

```sql
SELECT symbol,
       (MAX(close) FILTER (WHERE date = (SELECT MAX(date) FROM daily_prices)))
       AS last_close
FROM daily_prices GROUP BY symbol
```

Anything beyond simple aggregates — use `execute_python`
(`nirvana_data.history(symbol)` → daily OHLCV DataFrame; pandas/numpy
available). Standard factors:

- **Momentum**: trailing 3-mo and 6-mo return. Classic 12-1 momentum needs
  12 months of data — check the history length before claiming it.
- **Trend**: % distance from MA200 (or MA50 if history is short — label
  which).
- **Volatility**: annualized stdev of daily returns; flag the highest.
- **Liquidity sanity**: average dollar volume — a "winner" that trades thin
  is a caveat, not a pick.

### 3. Present the ranking

- One table: symbol, factor values, composite rank. Rank on each factor
  separately before compositing — don't average raw values with different
  units.
- Name the losers too; a screen that only shows winners hides the relative
  picture.
- State the data window: "based on {N} months of daily closes through
  {date}."

### 4. Persist if it's worth repeating

- `save_script(slug, code, description)` turns the screen into a named,
  re-runnable tool — parametrize the symbol list via `params`. Offer this
  when the user will plausibly re-run it.
- A recurring screen can carry a `schedule`; the output refreshes without
  being asked.
- For a durable dashboard of the results, hand off to the `view-authoring`
  skill.

## What to avoid

- Screening 3 symbols and calling it a factor ranking — below ~8 names,
  just compare them directly.
- Presenting a backtest of the screen as evidence it predicts; past factor
  spreads are context, not proof.
- Letting one symbol's missing data silently shrink the universe.

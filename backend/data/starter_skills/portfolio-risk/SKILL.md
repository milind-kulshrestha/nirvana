---
name: Portfolio risk read
description: Quantify concentration, correlation, beta, and drawdown across the user's actual holdings. Use when the user asks "how risky is my portfolio", "what happens if the market drops", or "am I too concentrated?"
---

## Workflow

### 1. Pull the book

- `get_portfolio_summary()` — total value, day change.
- `get_portfolio_positions()` — per-position market value (filter by account
  if asked).
- No positions? Say the risk read needs actual holdings and offer the
  watchlist-level scan instead. Don't fake weights from a watchlist.

### 2. Concentration (no Python needed)

- Weight per position = market value / total. Report top-1 and top-5 weight.
- Rules of thumb to *frame* (not enforce): top name > 20% or top 5 > 60% =
  concentrated book; say what a 30% drawdown in the top name alone would do
  to the total.
- Same-theme clustering counts: three semis positions are one bet on
  correlation days — group visibly related names before declaring
  diversification.

### 3. Statistical read (`execute_python`)

`nirvana_data.history(symbol)` per holding → daily returns DataFrame. Compute:

- **Portfolio beta** vs. `SPY` (regression of weighted portfolio returns on
  SPY returns). State the window ("~6 months daily" — that's what the cache
  typically holds; don't claim a 5-year beta from it).
- **Pairwise correlation** of the top positions; call out any pair > 0.8 —
  that's one position wearing two tickers.
- **Max drawdown** of the weighted portfolio over the available window.
- **What-if**: "market −10%" → beta-implied portfolio move, with the caveat
  that correlations rise in selloffs, so treat it as a floor on the damage.

Missing history for a holding? Exclude it from the statistics, keep it in
the concentration math, and say so.

### 4. Report

1. One-line verdict first: "Concentrated, high-beta book: top 3 = 55%,
   beta ≈ 1.4 vs. SPY."
2. The two or three numbers that drove the verdict, each with its window.
3. Flags ranked by size of the problem, not by order computed.
4. Next steps as options, not advice: an alert on the dominant position
   (`create_monitor`), deeper research on the highest-risk name, or a saved
   view to keep the weights visible.

## What to avoid

- Precision theater: beta to two decimals from six months of delayed daily
  data is a ~ number — present it as one.
- Calling a portfolio "diversified" from ticker count alone.
- Volatility scolding: the user's risk tolerance is theirs; your job is to
  make the risk visible, not to lecture.

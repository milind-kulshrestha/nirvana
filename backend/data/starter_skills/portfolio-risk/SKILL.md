---
name: Portfolio risk read
description: Quantify concentration, correlation, beta, and drawdown across the user's actual holdings. Use when the user asks "how risky is my portfolio", "what happens if the market drops", or "am I too concentrated?"
---

## Workflow

### 1. Pull the book & warm price history

- `get_portfolio()` — one read returns the summary (total value, day change)
  and per-position market values (filter by account if asked). Note the result
  handle (`rN`).
- No positions? Say the risk read needs actual holdings and offer the
  watchlist-level scan instead. Don't fake weights from a watchlist.
- Warm price history in batches via
  `stocks(operation="history", symbols=[...top holdings + "SPY"], months=12, interval="1d", adjusted=true)`
  (up to 15 symbols per call) so beta, correlations, and drawdowns run on fresh,
  aligned total-return series rather than stale or missing cache rows.

### 2. Compute concentration & statistical read in `execute_python`

Load the stored `get_portfolio` and `stocks` history handles via
`nirvana_data.result("rN")` — never do mental arithmetic over positions. Compute
and print:

- **Concentration**: exact position weights (`market_value / total`), top-1 and
  top-5 weights, and same-theme/sector cluster weights (three semis names are
  one bet on correlation days). Rules of thumb to *frame* (not enforce): top
  name > 20% or top 5 > 60% = concentrated book; compute the exact portfolio
  impact of a 30% drawdown in the top name alone.
- **Portfolio beta** vs. `SPY` (regression of weighted portfolio returns on
  SPY returns), printing exact sample start/end dates and `N` trading days.
- **Pairwise correlation** of the top positions; call out any pair > 0.8 —
  that's one position wearing two tickers.
- **Max drawdown** of the weighted portfolio over the exact fetched window.
- **What-if**: "market −10%" → beta-implied portfolio move, with the caveat
  that correlations rise in selloffs, so treat it as a floor on the damage.

Missing history for a holding (e.g. cash, money market, unlisted)? Exclude it
from the return statistics, keep it in the concentration math, and state that
explicitly.

### 3. Report

1. One-line verdict first: "Concentrated, high-beta book: top 3 = 55%,
   beta ≈ 1.4 vs. SPY."
2. The two or three numbers that drove the verdict, each with its exact window
   and `N`.
3. Flags ranked by size of the problem, not by order computed.
4. Next steps as options, not buy/sell advice: an alert on the dominant position
   (`alerts(operation="create")`), deeper research on the highest-risk name, or
   a saved view to keep the weights visible.

## What to avoid

- Doing mental arithmetic for weights or drawdown impacts instead of computing
  them in `execute_python`.
- Precision theater: beta from 6–12 months of daily data is a ~ number — present
  it with its window.
- Calling a portfolio "diversified" from ticker count alone.
- Volatility scolding: the user's risk tolerance is theirs; your job is to
  make the risk visible, not to lecture.

---
name: Empirical research
description: Test an investment hypothesis, factor, macro regime, or cross-asset signal quantitatively using long-span data and Python. Use when the user asks to "test", "backtest", "check whether X predicts Y", "replicate a factor", or run a statistical study.
---

## Workflow

Follow these steps in order. Do not skip straight to a narrative conclusion before running the numbers in Python.

### 1. Plan & falsifiable hypothesis (before data calls)

Write a concise `**Plan**` naming:
- **Hypothesis & null**: what relationship you are testing and what result would *reject* it.
- **Data & proxies**: exact tickers (`adjusted=true` total return) and FRED series IDs, plus why each proxy is acceptable (or where it falls short of the literature).
- **Method & minimum span**: frequency (`1mo` or `1wk` for multi-decade studies), signal lag (to prevent lookahead bias), and statistical test.

If the available history is too short for the claim (e.g. testing a multi-cycle macro factor on 18 months of ETF data), say so up front, switch to long FRED/monthly history (`macro` + `stocks history` with `months<=600, interval="1mo", adjusted=true`), or frame the output explicitly as exploratory only.

### 2. Pull primary long-span data

- Equities / ETFs: `stocks(operation="history", symbols=[...], months=360, interval="1mo", adjusted=true)` (batch up to 15 symbols in one call).
- Macro / credit / rates: `macro(operation="series", series_ids=[...], frequency="m")` (e.g. `BAA`, `AAA`, `DGS10`, `BAA10Y`, `BAMLC0A0CM`, `BAMLH0A0HYM2`, `T10Y2Y`, `CPIAUCSL`, `UNRATE`, `INDPRO`).
- Note the returned result handles (`r1`, `r2`, …). Never paste raw series back into code.

### 3. Compute in `execute_python`

Load series directly via `nirvana_data.result("rN")`, `nirvana_data.fred(...)`, or `nirvana_data.history(...)`. Every quantitative study must compute and print:

1. **Exact aligned sample**: start date, end date, observation count `N`, frequency, and any dropped/missing dates.
2. **Lookahead guard**: lag every predictive signal by at least 1 period (`signal.shift(1)`) before aligning with forward returns; account for macro publication lag when relevant.
3. **Core effect & significance**: annualized return / spread / regression slope, annualized vol, Sharpe, max drawdown, and `t`-statistic + p-value (use `statsmodels` HAC / Newey-West standard errors whenever returns overlap or residuals are autocorrelated).
4. **Sub-period / regime stability**: split the sample (e.g. first half vs. second half, or pre-2008 / post-2008 / post-2020) to verify the edge is not driven by one episode.
5. **Visual artifact**: save at least one clean chart (`matplotlib`, PNG) comparing cumulative performance, spread regimes, or rolling statistics so the user can inspect it on the canvas.

### 4. Stress-test & report

Structure the final writeup into four tight sections:

- **Verdict**: one-paragraph answer directly accepting, qualifying, or rejecting the hypothesis, citing exact `N`, sample span, effect size, and `t`-stat / p-value.
- **Results table**: full-sample and sub-period metrics (return, vol, Sharpe, max DD, `t`-stat, benchmark comparison).
- **Method & data limits**: exact proxies, frequency, lag convention, survivorship / proxy-tracking / turnover caveats.
- **What would overturn this**: the specific out-of-sample test, longer dataset, or regime shift that would change the verdict.

## What to avoid

- Doing mental arithmetic over tables or eyeballing charts instead of running `execute_python`.
- Reporting a high Sharpe or `R^2` without checking signal lag (lookahead bias) or sub-period decay.
- Treating a 2–3 year ETF backtest as proof of a structural factor.
- Offering a backtest as a live buy/sell recommendation.

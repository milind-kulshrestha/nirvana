---
name: Build the bear case
description: Construct a rigorous, specific bear thesis for a stock. Use when the user asks for the "risks", "downside", or "bear case".
---

## Workflow

### 1. Gather

- `filings(operation="facts", symbol, years=5)` — primary-source SEC XBRL multi-year revenue, gross/operating margins, FCF, debt, and share dilution trajectory.
- `filings(operation="read", symbol, form="10-K", section="Item 1A")` — actual 10-K Risk Factors text (use `read_result` to inspect specific risks; never fabricate page numbers).
- `stocks(operation="fundamentals", symbol)` & `stocks(operation="metrics", symbol)` — current multiples, returns, volatility, technicals.
- `stocks(operation="insider_trades", symbol)` — net Form 4 insider activity.
- `web_search(category="financial report")` (plus `web_fetch` on key primary sources if needed) — recent short theses, earnings Q&A pushback, or regulatory developments.

Compute margin trends, deceleration rates, and implied-multiple stress tests in `execute_python` from stored handles (`nirvana_data.result("rN")`).

### 2. Construct the case (three pillars)

For each, lead with the *specific* concern, then the data point.

**Fundamental degradation** — what's actually getting worse in the numbers?
- Margin compression? Quote the trend: "GM down 380 bps over 3 years."
- Revenue decel? "QoQ revenue growth dropped from 18% → 11% → 6%."
- Cash burn? "Operating cash flow turned negative in Q3 2025."

**Valuation risk** — what does the market need to believe for this to work?
- Multiple vs. history: "Trading at 38× forward — 5-yr median is 24×."
- If you grow revenue at consensus and margins compress 200 bps, what's the
  implied multiple? Spell it out.

**Specific catalyst risk** — what event could derail the thesis?
- Pipeline failure / patent cliff / customer concentration / regulatory.
- Quote 10-K Risk Factors verbatim if a specific risk is detailed there.

### 3. Insider signal (if relevant)

- Concentrated open-market buys near a low → constructive (against bear case).
- Cluster of officer sales at the top → bearish confirmation.
- Stock-comp tax-related sales → mostly noise; don't over-weight.

### 4. Trigger

End with: "What would change the view? Specifically: [one data point], by
[approximate timing]."

## What to avoid

- Generic risks ("macro slowdown", "competition") without numbers.
- Anchoring on price chart pessimism. Bear thesis must rest on fundamentals.
- Stacking three bear cases that all reduce to the same root cause.

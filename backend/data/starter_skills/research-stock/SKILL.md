---
name: Research a stock
description: Comprehensive single-name equity workup — business, financials, valuation, risks. Use when the user asks to "research", "analyze", or "look into" a specific stock.
---

## Workflow

Follow the steps in order; skip any that the user has already answered.

### 1. Clarify focus (one quick question, optional)

If the user's request is vague, ask one question:

> "Are you looking at this for short-term trade ideas or long-term ownership?"

If they've already specified, skip this.

### 2. Gather data (tools, in parallel where possible)

- `stocks(operation="quote", symbol)` — current price, change, 200-day MA.
- `stocks(operation="history", symbol, months=12, adjusted=true)` — recent total-return trend and drawdowns.
- `stocks(operation="fundamentals", symbol)` — current snapshot (margins, growth, balance sheet, valuation).
- `stocks(operation="metrics", symbol)` — multi-period performance and technicals.
- `stocks(operation="insider_trades", symbol)` — Form 4 activity, last 90 days.
- `filings(operation="facts", symbol, years=5)` — primary-source SEC XBRL 5-year revenue, operating income, FCF, debt, and share count trajectory.
- `filings(operation="list", symbol, forms=["10-K", "10-Q"], limit=4)` — locate the latest annual/quarterly filing; call `filings(operation="read", symbol, form="10-K", section="Item 1A")` or `"Item 7"` when filing specifics matter.
- For peer comparisons across 3+ names, use `stocks(operation="metrics", symbols=[...])` or fan out via `delegate_task`.

Use `execute_python` over the stored `filings` / `stocks` handles (`nirvana_data.result("rN")`) to compute multi-year CAGRs, margin deltas, or peer multiples — don't eyeball them.

### 3. Synthesis

Produce a short writeup with these sections:

**Snapshot** — price, change, market cap, P/E. One line.

**Business** — what the company does. Two sentences max unless the user is
unfamiliar with the name.

**Numbers that matter** — pick 3–5 metrics that drive the thesis. Don't dump
the full fundamentals table.

**Bull / bear** — two short paragraphs. Each must lead with the strongest point.

**Risk to watch** — one specific risk with a tracking metric.

### 4. Offer the next step

End with: "Want me to add this to a watchlist, or dig into [bear case / earnings
preview / sector comp]?"

## Output standards

- Cite every number with `(yfinance)` or `(SEC 10-K, 2026-02-12)`.
- Acknowledge data gaps. If a tool returns an empty envelope, say so.
- Do not pretend to know things the tools didn't return.

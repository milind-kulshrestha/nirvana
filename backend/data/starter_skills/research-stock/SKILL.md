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

- `stocks(operation="quote", symbol)` — current price, change, market cap.
- `get_history(symbol, period="6mo")` — recent trend, support/resistance.
- `get_fundamentals(symbol)` — margins, growth, balance sheet.
- `get_insider_trading(symbol, limit=20)` — Form 4 activity, last 90 days.

If the user mentioned a specific concern (margins, debt, growth), pull the
relevant `get_ratios(period="annual")` data.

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

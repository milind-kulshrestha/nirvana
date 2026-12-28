---
name: Earnings recap
description: Summarize a company's most recent earnings report in chat — beats/misses, guide, key call quotes. Use when the user asks about "last earnings" or "Q<N>" (use `earnings-analysis` instead when saving/updating a persistent research note).
---

## Workflow

### 1. Pull the data

- `stocks(operation="earnings", symbol)` — quarterly EPS / revenue trajectory.
- `stocks(operation="fundamentals", symbol)` — revenue trajectory, margins.
- `stocks(operation="quote", symbol)` — current price for context vs. the post-earnings move.
- `filings(operation="list", symbol, forms=["10-Q", "10-K", "8-K"], limit=6)` — check whether the 10-Q/10-K or earnings 8-K is filed, and pull `filings(operation="facts", symbol, years=3)` for primary GAAP history.

### 2. Pull call commentary & filing highlights

- If a recent 10-Q/10-K is on EDGAR, inspect MD&A via `filings(operation="read", symbol, form="10-Q", section="Item 2")` (or `Item 7` on a 10-K).
- Use `web_search(category="financial report")` (and `web_fetch` if needed) to locate earnings call commentary, guidance ranges, and Q&A highlights. Note the exact filing/release date.

### 3. Structure the recap

**Headline** — beat / miss / mixed, in one line.
> "MSFT Q1: revenue $X.X B (+Y% YoY), EPS $A.AA vs. $B.BB est — beat on top
> and bottom; cloud growth re-accelerated."

**Numbers** — 3-row table or 3 bullets:
- Revenue: actual / estimate / YoY change
- EPS: actual / estimate / YoY change
- Operating margin: actual / prior quarter / YoY change

**Guide** — what management said about the next quarter / full year. Quote the
range if given.

**What changed** — one paragraph: segment growth shifts, margin drivers, capex
guide changes, share repurchase changes.

**Risk callouts** — any new risk factor language in the 10-Q's MD&A or
forward-looking section.

### 4. Stock reaction

How did the stock move on the print? One sentence with the % change.

## Output standards

- Cite each number with its actual source, filing date, and section: `(yfinance, as of <as_of>)` or `(10-Q filed YYYY-MM-DD, Item 2 — MD&A)`. Never invent page numbers.
- If the SEC filing isn't available yet (filed late), note it: "10-Q not yet
  filed as of [date]."

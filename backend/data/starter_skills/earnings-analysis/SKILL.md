---
name: Earnings analysis
description: Research a company's earnings and persist/update the takeaways as a per-symbol workspace research doc. Use when asked to "update my thesis after earnings" or save an earnings note (use `earnings-recap` for a quick chat-only recap).
---

## Workflow

### 1. Read what's already on file

`workspace(operation="get", slug)` **first** (or `search` by subject to find
the note). `workspace(operation="save", template="research")` overwrites the
whole document — carry forward the thesis, metrics, and risks that still hold, and
revise what the new quarter changed. If nothing exists, you're writing the
first draft.

### 2. Pull the data

- `stocks(operation="earnings", symbol)` — quarterly revenue / net income / EPS trajectory.
- `filings(operation="facts", symbol, years=3)` — primary-source SEC XBRL GAAP trajectory (revenue, operating income, FCF, shares).
- `filings(operation="list", symbol, forms=["10-Q", "10-K", "8-K"], limit=4)` — check latest filing; call `filings(operation="read", symbol, form="10-Q", section="Item 2")` when MD&A detail matters.
- `stocks(operation="fundamentals", symbol)` — margins, valuation, balance-sheet ratios.
- `stocks(operation="quote", symbol)` — current price for context vs. the post-earnings move.
- `web_search` (and `web_fetch` on primary releases/transcripts) for management commentary and Q&A takeaways.

### 3. Compose the document

Structure the markdown body:

```markdown
## Investment Thesis
The 2–4 paragraph core argument. Revise, don't append.

## Key Metrics Rationale
Why the tracked metrics below matter for this company specifically.

## Earnings Call Insights
### Q2 2026 (most recent)
- Management commentary highlights
- Q&A takeaways

## Risks
- Concrete, falsifiable risks — not boilerplate.
```

### 4. Choose tracked metrics — bind what's live

Each metric is `{label, value?|binding?, trend?}`. Use a **binding** for
anything market-derived so the Research tab stays current; use a static
`value` for hand-computed or guided numbers:

```json
[
  {"label": "P/E", "binding": {"source": "fundamentals", "symbol": "AAPL", "field": "pe_ratio"}},
  {"label": "Services Revenue Growth", "value": "14.2%", "trend": "up"}
]
```

`trend` is your assertion (`up | down | flat`) — state the basis in the body.

### 5. Save

`workspace(operation="save", template="research", symbol, body, name, conviction, tags, metrics)`. Conviction is
one of `high | medium | low | none` — justify changes to it in the thesis.
`last_updated` is set automatically. The doc appears on the watchlist
Research tab for that symbol; tell the user it's there.

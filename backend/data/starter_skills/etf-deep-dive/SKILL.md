---
name: ETF deep dive
description: Analyze an ETF's holdings, concentration, and sector tilt — or the overlap between two ETFs. Use when the user asks "what's inside X", "is X diversified", or "how much do X and Y overlap?"
---

## Workflow

### 1. Pull the data

- `get_etf_holdings(symbol)` — top holdings with weights (cached 24 h).
- `stocks(operation="quote", symbol)` — price, day move, for the snapshot line.
- `get_etf_snapshot()` — where this ETF sits on the user's dashboard, if it's
  tracked there.
- Expense ratio, AUM, index methodology: usually not in the holdings payload —
  `web_search` the fund page and cite it.

If holdings come back empty (common for very new or non-US funds), say so and
fall back to `web_search` for the fund's published top-10.

### 2. Single-ETF read

**Snapshot** — price, day move, what the fund tracks. One line.

**Concentration** — weight of the top holding and the top 10. Frame it:
"Top 10 = 62% of the fund — this is a bet on mega-caps, not a broad index."
Note that published holdings are usually top-N only; say what share of the
fund the visible holdings cover before generalizing.

**Sector / theme tilt** — the 2–3 dominant sectors from the holdings. Where
holdings alone don't tell you (e.g. bond funds), say so.

**What you're really buying** — one paragraph: the concentrated names that
drive the fund's return. "SMH is ~20% NVDA — its day-to-day move is mostly an
NVDA trade."

### 3. Overlap (when comparing two ETFs)

- Pull holdings for both.
- Shared names: list them with both weights; sum the min-weight overlap
  ("~34% overlapped by weight").
- Verdict in one line: complementary, redundant, or nested (one is a subset
  bet on the other).
- Overlap on top-N holdings understates true overlap for broad funds — say so.

### 4. Offer the next step

If the ETF is worth tracking: `add_etf_symbol(symbol)` puts it on the ETF
dashboard. If a single holding dominates, offer to research that name.

## What to avoid

- Treating top-10 holdings as the whole fund.
- Comparing yield or expense figures without dating the source.
- Diversification theater: 500 names with 30% in the top 5 is still
  concentrated — weight math beats holding counts.

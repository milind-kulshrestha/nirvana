---
name: Read the yield curve
description: Interpret the current Treasury yield curve and tie it to cycle stage and sector positioning.
---

## Workflow

### 1. Pull the curve

Use `stocks(operation="quote")` on these proxies (Treasury futures / ETFs):

- 3M T-bill: `^IRX`
- 2Y: `^FVX` (5Y as proxy if 2Y unavailable) — or `SHY` ETF
- 10Y: `^TNX`
- 30Y: `^TYX`

If quotes are stale or missing, note it and proceed with what you have.

### 2. Compute the key spreads

- **2s10s** = 10Y − 2Y. Negative = inverted (recession signal historically).
- **3m10y** = 10Y − 3M. The Fed's preferred recession proxy.
- **5s30s** = 30Y − 5Y. Shape of the long end.

### 3. Read the shape

Map the spreads to a regime label:

| Shape | Signal |
|---|---|
| Steep, all positive | Early-cycle / recovery — financials, cyclicals favored |
| Flat | Late-cycle — defensives, quality |
| Inverted (2s10s < 0) | Slowdown / pre-recession — duration, staples |
| Bear-steepening (long end up faster) | Inflation worry / supply concern |
| Bull-steepening (short end down faster) | Cuts priced in — long duration |

### 4. Sector implication

Pick the 2–3 sectors most affected and name them. Don't list all 11.

### 5. One paragraph summary

Lead with the regime label, then the two most-decision-relevant spreads, then
the sector implication.

## Output

Cite every yield with the source: "10Y at 4.32% (yfinance, ^TNX)". If a yield
is older than 15 minutes, note staleness.

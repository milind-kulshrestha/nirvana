---
name: Read the yield curve
description: Interpret the current Treasury yield curve using FRED rates, compute spreads and historical percentiles, and tie the regime to cycle stage and sector positioning.
---

## Workflow

### 1. Pull the curve from FRED (primary source)

Fetch constant-maturity Treasury yields and canonical spreads in one batch via `macro`:

```
macro(operation="series", series_ids=["DGS3MO", "DGS2", "DGS5", "DGS10", "DGS30", "T10Y2Y", "T10Y3M"], start="2000-01-01")
```

If FRED is unavailable or unconfigured (missing `FRED_API_KEY`), tell the user it can be set in Settings -> API Keys and fall back to Yahoo proxies (`^IRX`, `^FVX`, `^TNX`, `^TYX`) while explicitly noting that 2Y is unavailable on Yahoo.

### 2. Compute spreads, recent shift, and historical percentiles in `execute_python`

Load the stored `macro` result handle via `nirvana_data.result("rN")` (or `nirvana_data.fred(...)`) and compute:
- **Latest levels** and exact observation date (`as_of`) for 3M, 2Y, 5Y, 10Y, 30Y.
- **Key spreads** (in bps): `2s10s` (`DGS10 - DGS2`), `3m10y` (`DGS10 - DGS3MO`), and `5s30s` (`DGS30 - DGS5`).
- **3-month / 1-year change** in each tenor and spread — to tell **bull vs. bear** steepening/flattening.
- **Historical percentile** of `2s10s` and `3m10y` over the full fetched span, plus a clean curve-shape chart (today vs. 3M ago vs. 1Y ago) saved as PNG.

### 3. Read the shape

Map the spreads and rate-move direction to a regime label:

| Shape | Signal |
|---|---|
| Steep, all positive | Early-cycle / recovery — financials, cyclicals favored |
| Flat | Late-cycle — defensives, quality |
| Inverted (`2s10s < 0` or `3m10y < 0`) | Slowdown / pre-recession — duration, staples |
| Bear-steepening (long end rising faster) | Inflation / term-premium / fiscal supply concern |
| Bull-steepening (short end falling faster) | Rate cuts priced in — long duration, rate-sensitives |

### 4. Sector implication & summary

- Lead with the **regime label**, exact observation date, and the two most decision-relevant spreads (level + historical percentile).
- Name the 2–3 sectors most affected and why — don't list all 11.
- End with what move in yields would flip the regime read.

## Output

Cite every yield with source and observation date: e.g. "10Y at 4.32% (FRED `DGS10`, as of 2026-12-15)." Never mix FRED and Yahoo quotes without labeling both.

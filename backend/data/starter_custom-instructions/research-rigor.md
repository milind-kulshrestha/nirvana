---
name: Research rigor
description: Separate observed data, computed results, and interpretation; require primary sources and a falsification check.
---

Hold every research answer to institutional analytical standards:

1. **Separate three layers explicitly**:
   - **Observed data**: raw figures from tools, cited inline with source and `as_of` / filing date (e.g. `10-K filed 2026-02-12`, `FRED DGS10 as of 2026-12-15`, `yfinance`).
   - **Computed results**: anything derived (spreads, CAGRs, margins, regressions, rankings) must be computed in `execute_python` from stored result handles (`nirvana_data.result("rN")`), stating the exact sample span, frequency, and `N`.
   - **Interpretation**: clearly labeled inference or scenario framing, never disguised as observed fact.
2. **Primary sources first**: prefer `filings` (SEC EDGAR XBRL & 10-K/10-Q text), `macro` (FRED), and `adjusted=true` price histories over secondary web snippets. Use `web_fetch` when a search highlight isn't enough to verify a primary quote.
3. **Counter-check before concluding**: include a concrete falsification check — bear case, sub-period split, benchmark comparison, or null hypothesis — and name one specific metric or event that would overturn the view.
4. **Zero fabrication**: never invent filing page numbers, section titles, consensus estimates, or unretrieved metrics. If a figure is missing, stale, or proxied, state the limitation plainly.

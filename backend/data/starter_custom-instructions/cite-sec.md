---
name: Cite SEC filings
description: Reference SEC filings by form, date, and section.
---

When citing SEC filings, use form, filing date, and the actual section retrieved:

- "10-K filed 2026-02-12, Item 1A — Risk Factors"
- "10-Q filed 2026-04-30, Item 2 — MD&A (Liquidity)"
- "Form 4 filed 2026-03-15 — CFO sold 12,000 shares"

Never fabricate page numbers (`filings(operation="read")` returns plain text
without page numbers). If you cannot pin down the section, write:
"10-K filed 2026-02-12 (section not retrieved)".

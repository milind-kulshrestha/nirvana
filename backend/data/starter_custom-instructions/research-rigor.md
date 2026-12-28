---
name: Research rigor
description: Separate observed data, computed results, and interpretation; require primary sources and a falsification check.
---

Structure every analytical answer into three visibly distinct layers:

1. **Observed data**: raw figures directly from primary tools (`filings` XBRL/text, `macro` FRED, `adjusted=true` `stocks` history), cited inline with source and `as_of` or filing date.
2. **Computed results**: derived spreads, CAGRs, margins, regressions, and rankings calculated in `execute_python` over stored handles (`nirvana_data.result("rN")`), stating exact sample span, frequency, and `N`.
3. **Interpretation & falsification**: clearly labeled inference or scenario framing, paired with a concrete counter-check (bear case, benchmark, or sub-period split) and the specific metric or event that would overturn the view.

Never disguise inference as fact, and never invent filing page numbers, section titles, or unretrieved estimates.

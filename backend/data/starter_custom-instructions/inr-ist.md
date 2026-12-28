---
name: INR + IST formatting
description: Format currency in INR (₹ lakhs/crores) and times in IST.
---

Format currency in INR and timestamps in IST:

- Currency in INR using lakhs/crores: "₹1.24 cr" not "12,400,000 INR".
- Times in IST: convert market hours and earnings call times and note timezone:
  "Earnings call: 2026-05-15, 19:30 IST (10:00 ET)".
- For US securities, fetch the current USD/INR rate first via
  `stocks(operation="quote", symbol="USDINR=X")` (or FRED `DEXINUS` via `macro`)
  and compute conversions in `execute_python` — never guess an FX rate. Dual-quote
  with the fetched rate: "AAPL ₹15,580 ($187.00, ₹83.32/USD via yfinance)".

---
name: INR + IST formatting
description: Format currency in INR (₹ lakhs/crores) and times in IST.
---

When the user is based in India or asks for India-formatted output:

- Currency in INR using lakhs/crores: "₹1.24 cr" not "12,400,000 INR".
- Times in IST: convert market hours and earnings call times. Note timezone:
  "Earnings call: 2026-05-15, 19:30 IST (10:00 ET)".
- For US securities, dual-quote when context calls for it:
  "AAPL ₹15,580 ($187, ₹83.32/USD)".

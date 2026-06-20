"""Calendar service — fetch + cache macro/earnings/corporate-events.

Data sources (all free):
  - FRED API (macro release dates) — needs a free ``FRED_API_KEY``.
  - Nasdaq public calendar API (earnings enrichment, dividends, IPOs, splits)
    — no key, but requires browser-like headers.
  - yfinance (primary earnings dates) via the provider registry.

Fetchers return raw normalized dicts; ``refresh_calendar_cache`` upserts them
into the ``calendar_events`` table. The natural key
``(event_type, title, event_date, ticker)`` makes refresh idempotent.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


# Releases the plan flags as market-moving. Matched case-insensitively as
# substrings against the FRED release name.
_HIGH_IMPORTANCE_KEYWORDS = (
    "consumer price index",  # CPI
    "employment situation",  # NFP
    "producer price index",  # PPI
    "gross domestic product",  # GDP
    "personal income and outlays",  # PCE
    "personal consumption expenditures",  # PCE (alt name)
    "fomc",  # FOMC
)


def classify_importance(title: str) -> str:
    """Classify a macro release title as ``high`` or ``medium`` importance.

    High = the market-moving releases named in the plan (CPI, NFP, FOMC, GDP,
    PPI, PCE). Everything else defaults to ``medium``.
    """
    if not title:
        return "medium"
    lowered = title.lower()
    for keyword in _HIGH_IMPORTANCE_KEYWORDS:
        if keyword in lowered:
            return "high"
    return "medium"

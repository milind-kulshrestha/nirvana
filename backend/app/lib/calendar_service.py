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

import datetime
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

FRED_RELEASES_URL = "https://api.stlouisfed.org/fred/releases/dates"

# Browser-like headers — Nasdaq's public API rejects default clients.
_NASDAQ_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}

_HTTP_TIMEOUT_S = 15.0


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


def _parse_date(value: str | None) -> datetime.date | None:
    """Parse an ISO ``YYYY-MM-DD`` string, returning None on bad input."""
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# FRED — macro release dates
# ---------------------------------------------------------------------------


def fetch_fred_releases(from_date: datetime.date, to_date: datetime.date) -> list[dict]:
    """Fetch scheduled macro release dates from FRED within ``[from, to]``.

    Returns normalized event dicts. Returns ``[]`` (logged) when no
    ``FRED_API_KEY`` is configured so a refresh degrades gracefully rather
    than failing the whole run.
    """
    api_key = settings.FRED_API_KEY
    if not api_key:
        logger.warning("calendar: FRED_API_KEY not configured; skipping macro releases")
        return []

    resp = httpx.get(
        FRED_RELEASES_URL,
        params={
            "api_key": api_key,
            "file_type": "json",
            "include_release_dates_with_no_data": "true",
            "realtime_start": from_date.isoformat(),
            "realtime_end": to_date.isoformat(),
        },
        timeout=_HTTP_TIMEOUT_S,
    )
    resp.raise_for_status()
    payload = resp.json()

    events: list[dict] = []
    for row in payload.get("release_dates", []):
        name = row.get("release_name")
        event_date = _parse_date(row.get("date"))
        if not name or event_date is None:
            continue
        if event_date < from_date or event_date > to_date:
            continue
        events.append(
            {
                "event_type": "macro",
                "title": name,
                "event_date": event_date,
                "event_time": None,
                "ticker": None,
                "importance": classify_importance(name),
                "source": "fred",
                "meta_json": {"release_id": row.get("release_id")},
            }
        )
    return events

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

import contextvars
import datetime
import logging

import httpx

from app.config import settings
from app.lib.config_manager import config_manager
from app.lib.providers.base import ProviderError
from app.lib.providers.registry import get_registry
from app.models.calendar_event import CalendarEvent

logger = logging.getLogger(__name__)

# How many days forward the daily refresh scans, by default.
DEFAULT_DAYS_AHEAD = 90

# Run-scoped collector of degraded source fetches. A source returning ``[]``
# because it threw / was skipped (no key) is otherwise indistinguishable from a
# genuinely event-free window; recording the failure here makes an empty refresh
# observable instead of silently masked. ``None`` outside a refresh run.
_run_failures: contextvars.ContextVar[list[dict] | None] = contextvars.ContextVar(
    "calendar_run_failures", default=None
)


def _record_source_failure(source: str, detail: str) -> None:
    """Note a degraded/failed source fetch on the active refresh run, if any."""
    failures = _run_failures.get()
    if failures is not None:
        failures.append({"source": source, "detail": detail})


# Mutable fields refreshed on an existing event (the natural key is immutable).
_MUTABLE_FIELDS = ("event_time", "importance", "source", "meta_json")

FRED_RELEASES_URL = "https://api.stlouisfed.org/fred/releases/dates"

NASDAQ_EARNINGS_URL = "https://api.nasdaq.com/api/calendar/earnings"
NASDAQ_DIVIDENDS_URL = "https://api.nasdaq.com/api/calendar/dividends"
NASDAQ_IPOS_URL = "https://api.nasdaq.com/api/calendar/ipos"
NASDAQ_SPLITS_URL = "https://api.nasdaq.com/api/calendar/splits"

# Nasdaq reporting-time codes -> our normalized BMO/AMC/TNS.
_NASDAQ_TIME_MAP = {
    "time-pre-market": "BMO",
    "time-after-hours": "AMC",
    "time-not-supplied": "TNS",
}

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


def _parse_us_date(value: str | None) -> datetime.date | None:
    """Parse a Nasdaq ``MM/DD/YYYY`` string, returning None on bad input."""
    if not value:
        return None
    try:
        return datetime.datetime.strptime(value.strip(), "%m/%d/%Y").date()
    except (ValueError, TypeError):
        return None


def _parse_money(value: str | None) -> float | None:
    """Parse a ``$1.23`` / ``5.69`` string to float, None when absent/unparseable."""
    if value is None:
        return None
    cleaned = str(value).replace("$", "").replace(",", "").replace("%", "").strip()
    if not cleaned or cleaned in ("N/A", "n/a", "--"):
        return None
    try:
        return float(cleaned)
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
        _record_source_failure("fred", "FRED_API_KEY not configured")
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


# ---------------------------------------------------------------------------
# Nasdaq — earnings enrichment + dividends / IPOs / splits
# ---------------------------------------------------------------------------


def _nasdaq_get(url: str, day: datetime.date) -> dict:
    """GET a Nasdaq calendar endpoint for one day; return ``{}`` on any failure.

    Nasdaq's public API is unauthenticated but brittle (blocks default clients,
    changes shape). Every caller must degrade gracefully, so all failures are
    swallowed here and surfaced as an empty payload.
    """
    try:
        resp = httpx.get(
            url,
            params={"date": day.isoformat()},
            headers=_NASDAQ_HEADERS,
            timeout=_HTTP_TIMEOUT_S,
        )
        resp.raise_for_status()
        return resp.json() or {}
    except Exception as exc:  # noqa: BLE001 — intentional graceful degradation
        logger.warning("calendar: Nasdaq fetch failed for %s (%s): %s", url, day, exc)
        _record_source_failure("nasdaq", f"{url} ({day}): {exc}")
        return {}


def fetch_nasdaq_earnings(day: datetime.date) -> dict[str, dict]:
    """Return ``{ticker: {time, eps_estimate, eps_actual, surprise}}`` for *day*.

    Used to enrich yfinance-sourced earnings events. Degrades to ``{}`` when
    Nasdaq is unreachable or returns an unexpected shape.
    """
    payload = _nasdaq_get(NASDAQ_EARNINGS_URL, day)
    rows = ((payload.get("data") or {}).get("rows")) or []
    out: dict[str, dict] = {}
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        out[symbol] = {
            "time": _NASDAQ_TIME_MAP.get(row.get("time"), "TNS"),
            "eps_estimate": _parse_money(row.get("epsForecast")),
            "eps_actual": _parse_money(row.get("eps")),
            "surprise": _parse_money(row.get("surprise")),
        }
    return out


def fetch_dividends(day: datetime.date) -> list[dict]:
    """Fetch dividend ex-date events from Nasdaq for *day*."""
    payload = _nasdaq_get(NASDAQ_DIVIDENDS_URL, day)
    rows = (((payload.get("data") or {}).get("calendar") or {}).get("rows")) or []
    events: list[dict] = []
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        ex_date = _parse_us_date(row.get("dividend_Ex_Date"))
        if not symbol or ex_date is None:
            continue
        events.append(
            {
                "event_type": "dividend",
                "title": f"{symbol} Dividend",
                "event_date": ex_date,
                "event_time": None,
                "ticker": symbol,
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {
                    "company_name": row.get("companyName"),
                    "dividend_rate": row.get("dividend_Rate"),
                    "payment_date": row.get("payment_Date"),
                    "record_date": row.get("record_Date"),
                },
            }
        )
    return events


def fetch_ipos(day: datetime.date) -> list[dict]:
    """Fetch priced-IPO events from Nasdaq for *day*."""
    payload = _nasdaq_get(NASDAQ_IPOS_URL, day)
    rows = (((payload.get("data") or {}).get("priced") or {}).get("rows")) or []
    events: list[dict] = []
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        priced_date = _parse_us_date(row.get("pricedDate")) or day
        if not symbol:
            continue
        events.append(
            {
                "event_type": "ipo",
                "title": f"{symbol} IPO",
                "event_date": priced_date,
                "event_time": None,
                "ticker": symbol,
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {
                    "company_name": row.get("companyName"),
                    "dollar_value": row.get("dollarValueOfSharesOffered"),
                },
            }
        )
    return events


def fetch_splits(day: datetime.date) -> list[dict]:
    """Fetch stock-split ex-date events from Nasdaq for *day*."""
    payload = _nasdaq_get(NASDAQ_SPLITS_URL, day)
    rows = ((payload.get("data") or {}).get("rows")) or []
    events: list[dict] = []
    for row in rows:
        symbol = (row.get("symbol") or "").strip().upper()
        ex_date = _parse_us_date(row.get("exDate"))
        ratio = (row.get("ratio") or "").strip()
        if not symbol or ex_date is None:
            continue
        title = f"{symbol} Split {ratio}".strip()
        events.append(
            {
                "event_type": "split",
                "title": title,
                "event_date": ex_date,
                "event_time": None,
                "ticker": symbol,
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {
                    "company_name": row.get("name"),
                    "ratio": ratio,
                    "payable_date": row.get("payableDate"),
                },
            }
        )
    return events


# ---------------------------------------------------------------------------
# Earnings — yfinance primary date/coverage + Nasdaq enrichment
# ---------------------------------------------------------------------------


def _earnings_date_for(symbol: str) -> dict | None:
    """Resolve next earnings date for *symbol* via the provider chain.

    Walks the ``earnings_calendar`` chain, returning the first provider's
    result. Provider failures are swallowed (logged) so one bad symbol can't
    fail the whole calendar refresh.
    """
    for provider in get_registry().chain("earnings_calendar"):
        try:
            result = provider.get_earnings_calendar(symbol)
        except ProviderError as exc:
            logger.warning("calendar: earnings date failed for %s: %s", symbol, exc)
            _record_source_failure("earnings", f"{symbol}: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 — defensive: never fail the run
            logger.warning("calendar: earnings date error for %s: %s", symbol, exc)
            _record_source_failure("earnings", f"{symbol}: {exc}")
            continue
        if result:
            return result
    return None


def fetch_earnings(
    symbols: list[str], from_date: datetime.date, to_date: datetime.date
) -> list[dict]:
    """Fetch earnings events for *symbols* whose next report falls in range.

    yfinance is the primary source for the report date (and a baseline EPS
    estimate); Nasdaq enriches each event with reporting time and EPS
    estimate/actual/surprise when available. Nasdaq failures degrade to
    yfinance-only data.
    """
    # First pass: yfinance dates, filtered to the window.
    pending: list[tuple[str, datetime.date, float | None]] = []
    for symbol in symbols:
        symbol = symbol.upper()
        result = _earnings_date_for(symbol)
        if not result:
            continue
        event_date = _parse_date(result.get("date"))
        if event_date is None or event_date < from_date or event_date > to_date:
            continue
        pending.append((symbol, event_date, result.get("eps_estimate")))

    # Second pass: enrich per unique date from Nasdaq (cached per day).
    nasdaq_by_day: dict[datetime.date, dict[str, dict]] = {}
    events: list[dict] = []
    for symbol, event_date, yf_estimate in pending:
        if event_date not in nasdaq_by_day:
            nasdaq_by_day[event_date] = fetch_nasdaq_earnings(event_date)
        enrich = nasdaq_by_day[event_date].get(symbol, {})

        events.append(
            {
                "event_type": "earnings",
                "title": f"{symbol} Earnings",
                "event_date": event_date,
                "event_time": enrich.get("time"),
                "ticker": symbol,
                "importance": "medium",
                "source": "yfinance",
                "meta_json": {
                    "eps_estimate": enrich.get("eps_estimate") or yf_estimate,
                    "eps_actual": enrich.get("eps_actual"),
                    "surprise": enrich.get("surprise"),
                },
            }
        )
    return events


# ---------------------------------------------------------------------------
# Cache refresh — gather all sources + idempotent upsert
# ---------------------------------------------------------------------------


def _today() -> datetime.date:
    """Today's date (wrapped so tests can pin it)."""
    return datetime.date.today()


def _calendar_symbols() -> list[str]:
    """Tickers to pull earnings for — union of watchlists + portfolio."""
    from app.database import SessionLocal
    from app.models.portfolio_position import PortfolioPosition
    from app.models.watchlist_item import WatchlistItem

    db = SessionLocal()
    try:
        symbols: set[str] = set()
        for (sym,) in db.query(WatchlistItem.symbol).distinct():
            if sym:
                symbols.add(sym.upper())
        for (sym,) in db.query(PortfolioPosition.symbol).distinct():
            if sym:
                symbols.add(sym.upper())
        return sorted(symbols)
    finally:
        db.close()


def upsert_events(db, events: list[dict]) -> dict:
    """Insert new events / update existing ones, keyed by the natural key.

    Natural key: ``(event_type, title, event_date, ticker)``. Existing rows
    have their mutable fields refreshed, making a re-run idempotent (no
    duplicate rows). Works in both SQLite and Postgres.
    """
    inserted = 0
    updated = 0
    for ev in events:
        existing = (
            db.query(CalendarEvent)
            .filter(
                CalendarEvent.event_type == ev["event_type"],
                CalendarEvent.title == ev["title"],
                CalendarEvent.event_date == ev["event_date"],
                CalendarEvent.ticker == ev.get("ticker"),
            )
            .first()
        )
        if existing is None:
            db.add(CalendarEvent(**ev))
            inserted += 1
        else:
            for field in _MUTABLE_FIELDS:
                if field in ev:
                    setattr(existing, field, ev[field])
            updated += 1
    db.commit()
    return {"inserted": inserted, "updated": updated}


def _gather_events(
    symbols: list[str], from_date: datetime.date, to_date: datetime.date
) -> list[dict]:
    """Collect events from all five sources for the window."""
    events: list[dict] = []
    events.extend(fetch_fred_releases(from_date, to_date))
    events.extend(fetch_earnings(symbols, from_date, to_date))

    # Nasdaq dividend/IPO/split calendars are per-day; walk the window.
    day = from_date
    while day <= to_date:
        events.extend(fetch_dividends(day))
        events.extend(fetch_ipos(day))
        events.extend(fetch_splits(day))
        day += datetime.timedelta(days=1)
    return events


def refresh_calendar_cache(db=None, days_ahead: int = DEFAULT_DAYS_AHEAD) -> dict:
    """Refresh ``calendar_events`` from all sources for ``[today, today+N]``.

    Idempotent: re-running upserts on the natural key rather than duplicating.
    Manages its own DB session when one is not supplied.
    """
    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()

    token = _run_failures.set([])
    try:
        from_date = _today()
        to_date = from_date + datetime.timedelta(days=days_ahead)
        symbols = _calendar_symbols()
        events = _gather_events(symbols, from_date, to_date)
        failures = _run_failures.get() or []
        stats = upsert_events(db, events)
        stats["gathered"] = len(events)
        stats["source_failures"] = len(failures)

        # Stamp the refresh marker only on a run that actually gathered events.
        # An empty run means every source degraded to [] (transient failure or a
        # skipped/unconfigured source), not that the calendar is genuinely
        # event-free — stamping it would falsely report the cache as "fresh"
        # over an empty table (#45). Leaving the marker untouched keeps a never-
        # successfully-loaded calendar distinguishable from "no events in range".
        if events:
            config_manager.set(
                "calendar.last_refreshed",
                datetime.datetime.utcnow().isoformat() + "Z",
            )
        else:
            logger.warning(
                "calendar: refresh gathered 0 events (%d degraded source fetches)"
                " — leaving last_refreshed unchanged",
                len(failures),
            )
        if failures:
            logger.warning(
                "calendar: %d degraded source fetches this run: %s",
                len(failures),
                ", ".join(f["source"] for f in failures),
            )
        logger.info(
            "calendar: refresh complete — %d inserted, %d updated (%d symbols,"
            " %d gathered, %d source failures)",
            stats["inserted"],
            stats["updated"],
            len(symbols),
            stats["gathered"],
            stats["source_failures"],
        )
        return stats
    finally:
        _run_failures.reset(token)
        if owns_session:
            db.close()

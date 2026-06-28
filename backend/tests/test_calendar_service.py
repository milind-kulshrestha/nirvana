"""Tests for app.lib.calendar_service — fetchers, classifier, refresh."""

import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib import calendar_service
from app.models.calendar_event import CalendarEvent


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


class _FakeResponse:
    """Minimal stand-in for an httpx.Response."""

    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


# ---------------------------------------------------------------------------
# Importance classifier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title",
    [
        "Consumer Price Index",
        "Employment Situation",
        "Gross Domestic Product",
        "Producer Price Index",
        "Personal Income and Outlays",
        "FOMC Press Conference",
    ],
)
def test_high_importance_releases(title):
    assert calendar_service.classify_importance(title) == "high"


@pytest.mark.parametrize(
    "title",
    [
        "Wholesale Trade",
        "Beige Book",
        "New Residential Sales",
        "",
    ],
)
def test_non_high_releases_default_medium(title):
    assert calendar_service.classify_importance(title) == "medium"


def test_classifier_is_case_insensitive():
    assert calendar_service.classify_importance("consumer price index") == "high"
    assert calendar_service.classify_importance("FOMC") == "high"


# ---------------------------------------------------------------------------
# FRED releases fetcher
# ---------------------------------------------------------------------------

_FRED_PAYLOAD = {
    "release_dates": [
        {
            "release_id": 10,
            "release_name": "Consumer Price Index",
            "date": "2026-07-10",
        },
        {
            "release_id": 50,
            "release_name": "Employment Situation",
            "date": "2026-07-03",
        },
        {"release_id": 99, "release_name": "Beige Book", "date": "2026-07-16"},
        # Out of range — must be filtered out.
        {
            "release_id": 11,
            "release_name": "Consumer Price Index",
            "date": "2026-09-10",
        },
        # Malformed rows — must be skipped, not crash.
        {"release_id": 12, "release_name": "Missing Date"},
        {"release_id": 13, "date": "2026-07-08"},
    ]
}


@pytest.fixture
def fred_key(monkeypatch):
    monkeypatch.setattr(
        calendar_service, "settings", SimpleNamespace(FRED_API_KEY="test-key")
    )


def test_fetch_fred_releases_parses_and_filters(monkeypatch, fred_key):
    captured = {}

    def fake_get(url, params=None, timeout=None, **kwargs):
        captured["url"] = url
        captured["params"] = params
        return _FakeResponse(_FRED_PAYLOAD)

    monkeypatch.setattr(calendar_service.httpx, "get", fake_get)

    events = calendar_service.fetch_fred_releases(
        datetime.date(2026, 7, 1), datetime.date(2026, 7, 31)
    )

    titles = {(e["title"], e["event_date"]) for e in events}
    assert ("Consumer Price Index", datetime.date(2026, 7, 10)) in titles
    assert ("Employment Situation", datetime.date(2026, 7, 3)) in titles
    assert ("Beige Book", datetime.date(2026, 7, 16)) in titles
    # September CPI is outside the window.
    assert ("Consumer Price Index", datetime.date(2026, 9, 10)) not in titles
    # Three valid in-window rows only.
    assert len(events) == 3

    cpi = next(e for e in events if e["title"] == "Consumer Price Index")
    assert cpi["event_type"] == "macro"
    assert cpi["source"] == "fred"
    assert cpi["ticker"] is None
    assert cpi["importance"] == "high"

    beige = next(e for e in events if e["title"] == "Beige Book")
    assert beige["importance"] == "medium"

    # API key forwarded to FRED.
    assert captured["params"]["api_key"] == "test-key"


def test_fetch_fred_releases_without_key_returns_empty(monkeypatch):
    monkeypatch.setattr(calendar_service, "settings", SimpleNamespace(FRED_API_KEY=""))

    def fail_get(*a, **k):  # pragma: no cover — must not be called
        raise AssertionError("FRED should not be called without a key")

    monkeypatch.setattr(calendar_service.httpx, "get", fail_get)
    assert (
        calendar_service.fetch_fred_releases(
            datetime.date(2026, 7, 1), datetime.date(2026, 7, 31)
        )
        == []
    )


# ---------------------------------------------------------------------------
# Nasdaq fetchers — dividends / IPOs / splits + earnings enrichment
# ---------------------------------------------------------------------------

_NASDAQ_DIVIDENDS = {
    "data": {
        "calendar": {
            "rows": [
                {
                    "symbol": "KO",
                    "companyName": "Coca-Cola Co",
                    "dividend_Ex_Date": "07/15/2026",
                    "payment_Date": "08/01/2026",
                    "record_Date": "07/16/2026",
                    "dividend_Rate": "0.46",
                },
                {"symbol": "", "dividend_Ex_Date": ""},  # junk row, skipped
            ]
        }
    }
}

_NASDAQ_IPOS = {
    "data": {
        "priced": {
            "rows": [
                {
                    "symbol": "XYZ",
                    "companyName": "XYZ Corp",
                    "pricedDate": "07/10/2026",
                    "dollarValueOfSharesOffered": "$200,000,000",
                }
            ]
        }
    }
}

_NASDAQ_SPLITS = {
    "data": {
        "rows": [
            {
                "symbol": "TSLA",
                "name": "Tesla Inc",
                "ratio": "3:1",
                "exDate": "07/15/2026",
                "payableDate": "07/20/2026",
            }
        ]
    }
}

_NASDAQ_EARNINGS = {
    "data": {
        "rows": [
            {
                "symbol": "AAPL",
                "name": "Apple Inc.",
                "time": "time-after-hours",
                "epsForecast": "$1.23",
                "eps": "$1.30",
                "surprise": "5.69",
            },
            {
                "symbol": "MSFT",
                "name": "Microsoft Corp",
                "time": "time-pre-market",
                "epsForecast": "$2.90",
                "eps": "",
                "surprise": "",
            },
        ]
    }
}


def test_fetch_dividends_parses_rows(monkeypatch):
    monkeypatch.setattr(
        calendar_service.httpx, "get", lambda *a, **k: _FakeResponse(_NASDAQ_DIVIDENDS)
    )
    events = calendar_service.fetch_dividends(datetime.date(2026, 7, 15))
    assert len(events) == 1
    ev = events[0]
    assert ev["event_type"] == "dividend"
    assert ev["ticker"] == "KO"
    assert ev["event_date"] == datetime.date(2026, 7, 15)
    assert ev["source"] == "nasdaq"
    assert ev["meta_json"]["dividend_rate"] == "0.46"


def test_fetch_ipos_parses_rows(monkeypatch):
    monkeypatch.setattr(
        calendar_service.httpx, "get", lambda *a, **k: _FakeResponse(_NASDAQ_IPOS)
    )
    events = calendar_service.fetch_ipos(datetime.date(2026, 7, 10))
    assert len(events) == 1
    ev = events[0]
    assert ev["event_type"] == "ipo"
    assert ev["ticker"] == "XYZ"
    assert ev["event_date"] == datetime.date(2026, 7, 10)


def test_fetch_splits_parses_rows(monkeypatch):
    monkeypatch.setattr(
        calendar_service.httpx, "get", lambda *a, **k: _FakeResponse(_NASDAQ_SPLITS)
    )
    events = calendar_service.fetch_splits(datetime.date(2026, 7, 15))
    assert len(events) == 1
    ev = events[0]
    assert ev["event_type"] == "split"
    assert ev["ticker"] == "TSLA"
    assert ev["event_date"] == datetime.date(2026, 7, 15)
    assert "3:1" in ev["title"]


def test_fetch_nasdaq_earnings_map_normalizes_eps(monkeypatch):
    monkeypatch.setattr(
        calendar_service.httpx, "get", lambda *a, **k: _FakeResponse(_NASDAQ_EARNINGS)
    )
    enrich = calendar_service.fetch_nasdaq_earnings(datetime.date(2026, 7, 30))
    assert set(enrich.keys()) == {"AAPL", "MSFT"}
    aapl = enrich["AAPL"]
    assert aapl["time"] == "AMC"
    assert aapl["eps_estimate"] == 1.23
    assert aapl["eps_actual"] == 1.30
    assert aapl["surprise"] == 5.69
    msft = enrich["MSFT"]
    assert msft["time"] == "BMO"
    assert msft["eps_actual"] is None


def test_nasdaq_fetcher_degrades_on_http_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("nasdaq down")

    monkeypatch.setattr(calendar_service.httpx, "get", boom)
    assert calendar_service.fetch_dividends(datetime.date(2026, 7, 15)) == []
    assert calendar_service.fetch_nasdaq_earnings(datetime.date(2026, 7, 30)) == {}


# ---------------------------------------------------------------------------
# Earnings — yfinance primary + Nasdaq enrichment
# ---------------------------------------------------------------------------


class _FakeProvider:
    """Stand-in earnings_calendar provider keyed by symbol."""

    def __init__(self, dates: dict):
        self._dates = dates

    def get_earnings_calendar(self, symbol):
        return self._dates.get(symbol)


def _patch_registry(monkeypatch, provider):
    fake_registry = SimpleNamespace(chain=lambda op: [provider])
    monkeypatch.setattr(calendar_service, "get_registry", lambda: fake_registry)


def test_fetch_earnings_uses_yfinance_dates_and_filters_range(monkeypatch):
    provider = _FakeProvider(
        {
            "AAPL": {"date": "2026-07-30", "eps_estimate": 1.23},
            "MSFT": {"date": "2026-09-01", "eps_estimate": 2.9},  # out of range
            "NODATE": None,
        }
    )
    _patch_registry(monkeypatch, provider)
    monkeypatch.setattr(calendar_service, "fetch_nasdaq_earnings", lambda day: {})

    events = calendar_service.fetch_earnings(
        ["AAPL", "MSFT", "NODATE"],
        datetime.date(2026, 7, 1),
        datetime.date(2026, 7, 31),
    )

    assert len(events) == 1
    ev = events[0]
    assert ev["event_type"] == "earnings"
    assert ev["ticker"] == "AAPL"
    assert ev["event_date"] == datetime.date(2026, 7, 30)
    assert ev["source"] == "yfinance"
    assert ev["meta_json"]["eps_estimate"] == 1.23


def test_fetch_earnings_enriches_from_nasdaq(monkeypatch):
    provider = _FakeProvider({"AAPL": {"date": "2026-07-30", "eps_estimate": 1.20}})
    _patch_registry(monkeypatch, provider)

    def fake_nasdaq(day):
        assert day == datetime.date(2026, 7, 30)
        return {
            "AAPL": {
                "time": "AMC",
                "eps_estimate": 1.25,
                "eps_actual": 1.31,
                "surprise": 4.8,
            }
        }

    monkeypatch.setattr(calendar_service, "fetch_nasdaq_earnings", fake_nasdaq)

    events = calendar_service.fetch_earnings(
        ["AAPL"], datetime.date(2026, 7, 1), datetime.date(2026, 7, 31)
    )
    ev = events[0]
    assert ev["event_time"] == "AMC"
    assert ev["meta_json"]["eps_actual"] == 1.31
    assert ev["meta_json"]["surprise"] == 4.8


def test_fetch_earnings_degrades_when_nasdaq_unavailable(monkeypatch):
    provider = _FakeProvider({"AAPL": {"date": "2026-07-30", "eps_estimate": 1.20}})
    _patch_registry(monkeypatch, provider)
    monkeypatch.setattr(calendar_service, "fetch_nasdaq_earnings", lambda day: {})

    events = calendar_service.fetch_earnings(
        ["AAPL"], datetime.date(2026, 7, 1), datetime.date(2026, 7, 31)
    )
    ev = events[0]
    # Still present from yfinance, just no enrichment.
    assert ev["ticker"] == "AAPL"
    assert ev["event_time"] is None
    assert ev["meta_json"]["eps_actual"] is None


def test_fetch_earnings_survives_provider_error(monkeypatch):
    class _BoomProvider:
        def get_earnings_calendar(self, symbol):
            from app.lib.providers.base import ProviderError

            raise ProviderError("yf down")

    _patch_registry(monkeypatch, _BoomProvider())
    monkeypatch.setattr(calendar_service, "fetch_nasdaq_earnings", lambda day: {})

    events = calendar_service.fetch_earnings(
        ["AAPL"], datetime.date(2026, 7, 1), datetime.date(2026, 7, 31)
    )
    assert events == []


# ---------------------------------------------------------------------------
# Idempotent upsert + refresh_calendar_cache
# ---------------------------------------------------------------------------


def _event(**over):
    base = {
        "event_type": "earnings",
        "title": "AAPL Earnings",
        "event_date": datetime.date(2026, 7, 30),
        "event_time": None,
        "ticker": "AAPL",
        "importance": "medium",
        "source": "yfinance",
        "meta_json": {"eps_estimate": 1.2},
    }
    base.update(over)
    return base


def test_upsert_events_inserts_new_rows(db):
    stats = calendar_service.upsert_events(
        db, [_event(), _event(ticker="MSFT", title="MSFT Earnings")]
    )
    assert stats["inserted"] == 2
    assert db.query(CalendarEvent).count() == 2


def test_upsert_events_is_idempotent_on_natural_key(db):
    calendar_service.upsert_events(db, [_event()])
    # Re-run with an enriched copy: same natural key, new meta + time.
    calendar_service.upsert_events(
        db, [_event(event_time="AMC", meta_json={"eps_actual": 1.31})]
    )
    rows = db.query(CalendarEvent).all()
    assert len(rows) == 1  # no duplicate
    assert rows[0].event_time == "AMC"  # mutable field updated
    assert rows[0].meta_json == {"eps_actual": 1.31}


def test_refresh_calendar_cache_populates_all_five_types(monkeypatch, db):
    today = datetime.date(2026, 7, 15)

    monkeypatch.setattr(
        calendar_service,
        "fetch_fred_releases",
        lambda f, t: [
            {
                "event_type": "macro",
                "title": "Consumer Price Index",
                "event_date": today,
                "event_time": None,
                "ticker": None,
                "importance": "high",
                "source": "fred",
                "meta_json": {},
            }
        ],
    )
    monkeypatch.setattr(
        calendar_service,
        "fetch_earnings",
        lambda symbols, f, t: [_event(event_date=today)],
    )
    monkeypatch.setattr(
        calendar_service,
        "fetch_dividends",
        lambda day: [
            {
                "event_type": "dividend",
                "title": "KO Dividend",
                "event_date": today,
                "event_time": None,
                "ticker": "KO",
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {},
            }
        ]
        if day == today
        else [],
    )
    monkeypatch.setattr(
        calendar_service,
        "fetch_ipos",
        lambda day: [
            {
                "event_type": "ipo",
                "title": "XYZ IPO",
                "event_date": today,
                "event_time": None,
                "ticker": "XYZ",
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {},
            }
        ]
        if day == today
        else [],
    )
    monkeypatch.setattr(
        calendar_service,
        "fetch_splits",
        lambda day: [
            {
                "event_type": "split",
                "title": "TSLA Split 3:1",
                "event_date": today,
                "event_time": None,
                "ticker": "TSLA",
                "importance": "low",
                "source": "nasdaq",
                "meta_json": {},
            }
        ]
        if day == today
        else [],
    )
    monkeypatch.setattr(calendar_service, "_calendar_symbols", lambda: ["AAPL"])
    monkeypatch.setattr(calendar_service, "_today", lambda: today)

    stats = calendar_service.refresh_calendar_cache(db, days_ahead=0)

    types = {row.event_type for row in db.query(CalendarEvent).all()}
    assert types == {"macro", "earnings", "dividend", "ipo", "split"}
    assert stats["inserted"] == 5

    # Idempotent: a second run inserts nothing new.
    stats2 = calendar_service.refresh_calendar_cache(db, days_ahead=0)
    assert stats2["inserted"] == 0
    assert db.query(CalendarEvent).count() == 5


_MARKER_EVENT = {
    "event_type": "earnings",
    "title": "AAPL Earnings",
    "event_date": datetime.date(2026, 7, 15),
    "event_time": "BMO",
    "ticker": "AAPL",
    "importance": "medium",
    "source": "yfinance",
    "meta_json": {},
}


def test_refresh_writes_last_refreshed_marker(monkeypatch, db):
    """A successful refresh stamps the calendar.last_refreshed config marker."""
    today = datetime.date(2026, 7, 15)
    monkeypatch.setattr(
        calendar_service,
        "_gather_events",
        lambda symbols, frm, to: [dict(_MARKER_EVENT)],
    )
    monkeypatch.setattr(calendar_service, "_calendar_symbols", lambda: ["AAPL"])
    monkeypatch.setattr(calendar_service, "_today", lambda: today)

    set_mock = MagicMock()
    monkeypatch.setattr(calendar_service.config_manager, "set", set_mock)

    calendar_service.refresh_calendar_cache(db, days_ahead=0)

    set_mock.assert_called_once()
    key, value = set_mock.call_args.args
    assert key == "calendar.last_refreshed"
    # Value is a parseable ISO-8601 timestamp.
    datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_refresh_skips_marker_when_upsert_fails(monkeypatch, db):
    """A failed upsert must not stamp the marker (marks only successful runs)."""
    today = datetime.date(2026, 7, 15)
    monkeypatch.setattr(
        calendar_service,
        "_gather_events",
        lambda symbols, frm, to: [dict(_MARKER_EVENT)],
    )
    monkeypatch.setattr(calendar_service, "_calendar_symbols", lambda: ["AAPL"])
    monkeypatch.setattr(calendar_service, "_today", lambda: today)

    def boom(_db, _events):
        raise RuntimeError("db down")

    monkeypatch.setattr(calendar_service, "upsert_events", boom)
    set_mock = MagicMock()
    monkeypatch.setattr(calendar_service.config_manager, "set", set_mock)

    with pytest.raises(RuntimeError):
        calendar_service.refresh_calendar_cache(db, days_ahead=0)

    set_mock.assert_not_called()


def test_refresh_skips_marker_when_zero_events_gathered(monkeypatch, db):
    """A run that gathers 0 events must NOT advance last_refreshed.

    Regression for #45: an empty refresh (every source transiently degraded to
    []) used to stamp the marker anyway, so the UI reported itself "fresh" over
    an empty table — indistinguishable from "no events in range".
    """
    today = datetime.date(2026, 7, 15)
    monkeypatch.setattr(calendar_service, "_gather_events", lambda symbols, frm, to: [])
    monkeypatch.setattr(calendar_service, "_calendar_symbols", lambda: ["AAPL"])
    monkeypatch.setattr(calendar_service, "_today", lambda: today)

    set_mock = MagicMock()
    monkeypatch.setattr(calendar_service.config_manager, "set", set_mock)

    stats = calendar_service.refresh_calendar_cache(db, days_ahead=0)

    # Marker untouched — an empty run is not "fresh".
    set_mock.assert_not_called()
    assert stats["inserted"] == 0
    assert stats["gathered"] == 0


def test_refresh_records_degraded_source_fetches(monkeypatch, db):
    """Source fetches that throw / are skipped are observable, not silently [].

    Regression for #45: FRED (no key) and Nasdaq (HTTP error) degrade to empty,
    but the run must surface a source-failure count so an empty refresh is
    distinguishable from a genuinely event-free window.
    """
    today = datetime.date(2026, 7, 15)
    monkeypatch.setattr(calendar_service, "settings", SimpleNamespace(FRED_API_KEY=""))

    def boom(*a, **k):
        raise RuntimeError("nasdaq down")

    monkeypatch.setattr(calendar_service.httpx, "get", boom)
    monkeypatch.setattr(calendar_service, "_calendar_symbols", lambda: [])
    monkeypatch.setattr(calendar_service, "_today", lambda: today)

    set_mock = MagicMock()
    monkeypatch.setattr(calendar_service.config_manager, "set", set_mock)

    stats = calendar_service.refresh_calendar_cache(db, days_ahead=0)

    assert stats["gathered"] == 0
    # FRED skip + three Nasdaq calendars (dividends/ipos/splits) all degraded.
    assert stats["source_failures"] >= 1
    set_mock.assert_not_called()

"""Tests for calendar API routes — events query + manual refresh."""

import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routes.auth import get_current_user
from app.routes import calendar as calendar_routes
from app.models.calendar_event import CalendarEvent


TODAY = datetime.date.today()


def _event(**overrides):
    """Build a CalendarEvent with sensible defaults, overridable per field."""
    base = dict(
        event_type="earnings",
        title="AAPL Earnings",
        event_date=TODAY + datetime.timedelta(days=10),
        event_time="BMO",
        ticker="AAPL",
        importance="medium",
        source="yfinance",
        meta_json={"eps_estimate": 1.23},
    )
    base.update(overrides)
    return CalendarEvent(**base)


def _make_client(events, last_refreshed=None):
    """Build a TestClient over the calendar router with a seeded in-memory DB.

    ``last_refreshed`` patches the config marker the /events meta reads.
    """
    import app.models  # noqa: F401 — register all ORM models on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    seed = Session()
    for ev in events:
        seed.add(ev)
    seed.commit()
    seed.close()

    test_app = FastAPI()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    from app.models.user import User

    fake_user = User(id=1, email="test@test.com", password_hash="x")
    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = lambda: fake_user
    test_app.include_router(calendar_routes.router, prefix="/api/calendar")

    client = TestClient(test_app)
    client._last_refreshed = last_refreshed
    return client


@pytest.fixture
def patched_marker():
    """Patch the config marker the /events route reads, per-test."""
    with patch.object(calendar_routes.config_manager, "get") as mock_get:
        yield mock_get


# ---------------------------------------------------------------------------
# GET /events — default window
# ---------------------------------------------------------------------------


def test_events_default_window_excludes_far_future(patched_marker):
    patched_marker.return_value = None
    client = _make_client(
        [
            _event(event_date=TODAY + datetime.timedelta(days=10)),
            _event(
                title="LATE Earnings",
                ticker="LATE",
                event_date=TODAY + datetime.timedelta(days=200),
            ),
        ]
    )
    resp = client.get("/api/calendar/events")
    assert resp.status_code == 200
    body = resp.json()
    tickers = [e["ticker"] for e in body["events"]]
    assert tickers == ["AAPL"]  # the +200d event is outside [today, today+90]


def test_events_shape_and_meta(patched_marker):
    patched_marker.return_value = "2026-06-20T12:00:00Z"
    client = _make_client([_event(event_date=TODAY + datetime.timedelta(days=5))])
    resp = client.get("/api/calendar/events")
    body = resp.json()
    assert body["meta"]["last_refreshed"] == "2026-06-20T12:00:00Z"
    ev = body["events"][0]
    assert set(ev) == {
        "id",
        "type",
        "title",
        "date",
        "time",
        "ticker",
        "importance",
        "source",
        "meta",
    }
    assert ev["type"] == "earnings"
    assert ev["date"] == (TODAY + datetime.timedelta(days=5)).isoformat()
    assert ev["meta"] == {"eps_estimate": 1.23}


def test_events_meta_null_before_first_refresh(patched_marker):
    patched_marker.return_value = None
    client = _make_client([_event()])
    resp = client.get("/api/calendar/events")
    assert resp.json()["meta"]["last_refreshed"] is None


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------


def test_events_date_range_filter(patched_marker):
    patched_marker.return_value = None
    client = _make_client(
        [
            _event(ticker="A", event_date=TODAY + datetime.timedelta(days=2)),
            _event(ticker="B", event_date=TODAY + datetime.timedelta(days=10)),
            _event(ticker="C", event_date=TODAY + datetime.timedelta(days=40)),
        ]
    )
    frm = (TODAY + datetime.timedelta(days=5)).isoformat()
    to = (TODAY + datetime.timedelta(days=20)).isoformat()
    resp = client.get(f"/api/calendar/events?from={frm}&to={to}")
    tickers = [e["ticker"] for e in resp.json()["events"]]
    assert tickers == ["B"]


def test_events_inclusive_bounds(patched_marker):
    patched_marker.return_value = None
    edge = TODAY + datetime.timedelta(days=7)
    client = _make_client([_event(ticker="EDGE", event_date=edge)])
    resp = client.get(
        f"/api/calendar/events?from={edge.isoformat()}&to={edge.isoformat()}"
    )
    assert [e["ticker"] for e in resp.json()["events"]] == ["EDGE"]


def test_events_type_filter_repeatable(patched_marker):
    patched_marker.return_value = None
    client = _make_client(
        [
            _event(event_type="earnings", ticker="AAPL"),
            _event(event_type="macro", title="CPI", ticker=None),
            _event(event_type="dividend", title="AAPL Dividend", ticker="AAPL"),
        ]
    )
    resp = client.get("/api/calendar/events?type=earnings&type=macro")
    types = sorted(e["type"] for e in resp.json()["events"])
    assert types == ["earnings", "macro"]


def test_events_unknown_type_ignored(patched_marker):
    patched_marker.return_value = None
    client = _make_client([_event(event_type="earnings")])
    resp = client.get("/api/calendar/events?type=earnings&type=bogus")
    assert resp.status_code == 200
    assert [e["type"] for e in resp.json()["events"]] == ["earnings"]


def test_events_ticker_case_insensitive_exact(patched_marker):
    patched_marker.return_value = None
    client = _make_client(
        [
            _event(ticker="AAPL"),
            _event(title="MSFT Earnings", ticker="MSFT"),
        ]
    )
    resp = client.get("/api/calendar/events?ticker=aapl")
    assert [e["ticker"] for e in resp.json()["events"]] == ["AAPL"]


def test_events_sorted_by_date_asc(patched_marker):
    patched_marker.return_value = None
    client = _make_client(
        [
            _event(ticker="C", event_date=TODAY + datetime.timedelta(days=30)),
            _event(ticker="A", event_date=TODAY + datetime.timedelta(days=5)),
            _event(ticker="B", event_date=TODAY + datetime.timedelta(days=15)),
        ]
    )
    resp = client.get("/api/calendar/events")
    assert [e["ticker"] for e in resp.json()["events"]] == ["A", "B", "C"]


# ---------------------------------------------------------------------------
# Edge cases — empty ranges return [] not error
# ---------------------------------------------------------------------------


def test_events_from_after_to_returns_empty(patched_marker):
    patched_marker.return_value = None
    client = _make_client([_event()])
    frm = (TODAY + datetime.timedelta(days=20)).isoformat()
    to = (TODAY + datetime.timedelta(days=5)).isoformat()
    resp = client.get(f"/api/calendar/events?from={frm}&to={to}")
    assert resp.status_code == 200
    assert resp.json()["events"] == []


def test_events_empty_window_returns_empty(patched_marker):
    patched_marker.return_value = None
    client = _make_client([_event(event_date=TODAY + datetime.timedelta(days=10))])
    frm = (TODAY + datetime.timedelta(days=40)).isoformat()
    to = (TODAY + datetime.timedelta(days=50)).isoformat()
    resp = client.get(f"/api/calendar/events?from={frm}&to={to}")
    assert resp.status_code == 200
    assert resp.json()["events"] == []


# ---------------------------------------------------------------------------
# POST /refresh
# ---------------------------------------------------------------------------


def test_refresh_returns_202_and_schedules(patched_marker):
    patched_marker.return_value = None
    client = _make_client([])
    with patch.object(calendar_routes, "refresh_calendar_cache") as mock_refresh:
        resp = client.post("/api/calendar/refresh")
    assert resp.status_code == 202
    assert resp.json() == {"status": "started"}
    # BackgroundTasks run after the response is sent; TestClient awaits them.
    mock_refresh.assert_called_once()

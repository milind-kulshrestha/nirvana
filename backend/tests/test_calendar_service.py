"""Tests for app.lib.calendar_service — fetchers, classifier, refresh."""

import datetime
from types import SimpleNamespace

import pytest

from app.lib import calendar_service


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

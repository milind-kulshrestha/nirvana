"""Tests for GET /api/radar/snapshot (issue #186)."""

import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.briefing import NewsItem, NewsSymbolLink
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.routes import radar as radar_routes
from app.routes.auth import get_current_user

REGIME = {
    "as_of": "2026-09-26T12:00:00+00:00",
    "regime": "neutral",
    "score": 55,
    "components": [
        {
            "key": "vix",
            "label": "VIX",
            "value": 18.2,
            "contribution": 3,
            "stale": False,
        },
        {
            "key": "breadth",
            "label": "Breadth",
            "value": None,
            "contribution": None,
            "stale": True,
        },
    ],
    "meta": {"provider": "computed", "inputs_stale": ["breadth"]},
}


def _quote(symbol):
    if symbol == "CL=F":
        return {"data": None, "meta": {"error": "provider down", "is_stale": False}}
    return {
        "data": {"price": 4.21 if symbol == "^TNX" else 100.0, "change_percent": 1.5},
        "meta": {"error": None, "is_stale": symbol == "GC=F"},
    }


@pytest.fixture
def client(monkeypatch):
    import app.models  # noqa: F401 — register all ORM models on Base.metadata

    radar_routes.clear_cache()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    seed = Session()
    seed.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    seed.add(Watchlist(id=1, user_id=1, name="Core"))
    seed.add(WatchlistItem(watchlist_id=1, symbol="AAPL"))
    now = datetime.datetime.utcnow()
    for i, (title, sym, hours_ago) in enumerate(
        [
            ("Apple beats", "AAPL", 2),
            ("Apple older", "AAPL", 10),
            ("Apple ancient", "AAPL", 48),  # outside 36h
            ("Tesla news", "TSLA", 1),  # not a holding
        ],
        start=1,
    ):
        seed.add(
            NewsItem(
                id=i,
                guid_hash=f"h{i}",
                feed_name="Reuters",
                feed_url="https://x",
                title=title,
                link=f"https://x/{i}",
                source_tier=1,
                published_at=now - datetime.timedelta(hours=hours_ago),
            )
        )
        seed.add(
            NewsSymbolLink(
                news_item_id=i, symbol=sym, match_kind="ticker", matched_text=sym
            )
        )
    seed.commit()
    seed.close()

    monkeypatch.setattr(
        radar_routes.market_internals, "regime_for_user", lambda db, uid: REGIME
    )
    monkeypatch.setattr(
        radar_routes,
        "convergence",
        lambda db, uid: [{"subject": "AAPL", "convergence_score": 80}],
    )
    monkeypatch.setattr(radar_routes.market_data, "get_quote", _quote)
    monkeypatch.setattr(
        radar_routes.market_data,
        "get_ohlcv",
        lambda sym, days=30: {
            "data": [{"close": 95.0}, {"close": 98.0}, {"close": 100.0}],
            "meta": {"error": None, "is_stale": False},
        },
    )

    test_app = FastAPI()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = lambda: User(
        id=1, email="local@nirvana.app", password_hash="x"
    )
    test_app.include_router(radar_routes.router, prefix="/api/radar")
    return TestClient(test_app)


def test_snapshot_shape(client):
    body = client.get("/api/radar/snapshot").json()
    assert set(body) == {
        "as_of",
        "regime",
        "tiles",
        "sectors",
        "holdings_news",
        "convergence",
        "recent_signals",
        "news_last_fetched",
        "errors",
    }
    assert body["regime"] == REGIME
    assert body["convergence"] == [{"subject": "AAPL", "convergence_score": 80}]
    assert body["errors"] == {}
    assert body["recent_signals"] == []
    assert body["news_last_fetched"] is not None
    assert [t["symbol"] for t in body["tiles"]] == radar_routes.TILE_SYMBOLS
    assert [s["symbol"] for s in body["sectors"]] == [
        sym for sym, _ in radar_routes.SECTOR_ETFS
    ]


def test_tiles_honor_envelope_meta(client):
    tiles = {t["symbol"]: t for t in client.get("/api/radar/snapshot").json()["tiles"]}
    assert tiles["CL=F"] == {"symbol": "CL=F", "error": "provider down"}
    assert tiles["GC=F"]["stale"] is True
    assert tiles["^GSPC"] == {
        "symbol": "^GSPC",
        "price": 100.0,
        "change_percent": 1.5,
        "stale": False,
        "sparkline": [0.0, 0.6, 1.0],
    }
    # ^TNX passes through as-is (yield percent), same as market_internals.
    assert tiles["^TNX"]["price"] == 4.21


def test_tile_sparkline_degrades_when_ohlcv_fails(client, monkeypatch):
    def bad_ohlcv(*a, **k):
        raise RuntimeError("cache miss")

    monkeypatch.setattr(radar_routes.market_data, "get_ohlcv", bad_ohlcv)
    tiles = {t["symbol"]: t for t in client.get("/api/radar/snapshot").json()["tiles"]}
    assert "sparkline" not in tiles["^GSPC"]
    assert tiles["^GSPC"]["price"] == 100.0


def test_holdings_news_last_36h_newest_first(client):
    news = client.get("/api/radar/snapshot").json()["holdings_news"]
    assert [n["title"] for n in news] == ["Apple beats", "Apple older"]
    first = news[0]
    assert first["symbols"] == ["AAPL"]
    assert first["source"] == "Reuters"
    assert first["tier"] == 1
    assert first["link"] == "https://x/1"
    assert first["published_at"].endswith("Z")


def test_failing_legs_degrade_not_500(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("regime exploded")

    monkeypatch.setattr(radar_routes.market_internals, "regime_for_user", boom)
    monkeypatch.setattr(radar_routes, "convergence", boom)
    monkeypatch.setattr(radar_routes.market_data, "get_quote", boom)
    resp = client.get("/api/radar/snapshot")
    assert resp.status_code == 200
    body = resp.json()
    assert body["regime"] is None
    assert body["convergence"] == []
    assert body["tiles"] == []
    assert body["sectors"] == []
    assert set(body["errors"]) == {"regime", "convergence", "tiles", "sectors"}
    assert len(body["holdings_news"]) == 2


def test_snapshot_cache_and_force_refresh(client, monkeypatch):
    calls = {"quote": 0, "news": 0}
    orig_quote = radar_routes.market_data.get_quote

    def counting_quote(sym):
        calls["quote"] += 1
        return orig_quote(sym)

    monkeypatch.setattr(radar_routes.market_data, "get_quote", counting_quote)
    monkeypatch.setattr(
        radar_routes.briefing_feeds,
        "refresh_news_feeds",
        lambda db, uid: calls.__setitem__("news", calls["news"] + 1) or 0,
    )

    first = client.get("/api/radar/snapshot")
    assert first.status_code == 200
    after_first = calls["quote"]
    assert after_first > 0
    assert calls["news"] == 0

    # Second call within TTL hits the cache without re-fetching quotes.
    second = client.get("/api/radar/snapshot")
    assert second.status_code == 200
    assert calls["quote"] == after_first

    # ?refresh=true bypasses cache and triggers live RSS feed staging.
    third = client.get("/api/radar/snapshot?refresh=true")
    assert third.status_code == 200
    assert calls["quote"] > after_first
    assert calls["news"] == 1

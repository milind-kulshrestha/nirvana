"""HTTP layer over the prediction-markets data layer (issue #143).

Thin router: consumes envelopes from ``app.lib.prediction_markets`` /
``market_cache`` / ``prediction_arbitrage`` and maps ``meta.error_class`` to an
HTTP status per the securities-route conventions. Tests monkeypatch the data
layer so no network / DuckDB is touched.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.lib.agent.market_envelope import wrap_market_result
from app.lib.providers.base import (
    ProviderError,
    SymbolNotFoundError,
    ProviderTimeoutError,
)
from app.routes import prediction_markets as pm_routes


_MARKET = {
    "platform": "polymarket",
    "market_id": "512329",
    "question": "Will the Fed cut rates in September?",
    "status": "active",
    "yes_mid": 0.65,
    "yes_spread": 0.02,
    "volume_24h": 2345.6,
    "days_until_close": 85.0,
    "url": "https://polymarket.com/market/fed-cut-september",
}

_ARB_ROW = {
    "scan_id": 7,
    "detected_at": "2026-07-08T12:00:00+00:00",
    "buy_platform": "polymarket",
    "sell_platform": "kalshi",
    "buy_question": "Fed cut?",
    "sell_question": "Fed cut in Sep?",
    "buy_price": 0.62,
    "sell_price": 0.68,
    "profit_pct": 6.0,
    "liquidity_score": 0.8,
    "match_similarity": 0.9,
    "is_actionable": True,
}


def _ok(data, symbol="all"):
    return wrap_market_result(data=data, symbol=symbol, source="test", ttl_seconds=60)


def _fail(exc, symbol="all"):
    return wrap_market_result(
        data=None,
        symbol=symbol,
        source="unavailable",
        ttl_seconds=0,
        error=str(exc),
        error_class=type(exc).__name__,
    )


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(pm_routes.router, prefix="/api/prediction-markets")
    return TestClient(app)


# --- GET /search --------------------------------------------------------------


def test_search_returns_markets(client, monkeypatch):
    captured = {}

    def fake_get_markets(platform=None, status="active", query=None, limit=50):
        captured.update(platform=platform, status=status, query=query, limit=limit)
        return _ok([_MARKET])

    monkeypatch.setattr(pm_routes.prediction_markets, "get_markets", fake_get_markets)
    r = client.get("/api/prediction-markets/search?q=fed&platform=polymarket&limit=10")

    assert r.status_code == 200
    body = r.json()
    assert body["markets"][0]["market_id"] == "512329"
    assert captured == {
        "platform": "polymarket",
        "status": "active",
        "query": "fed",
        "limit": 10,
    }


def test_search_empty_ok(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.prediction_markets, "get_markets", lambda **k: _ok([])
    )
    r = client.get("/api/prediction-markets/search")
    assert r.status_code == 200
    assert r.json()["markets"] == []


def test_search_provider_failure_502(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.prediction_markets,
        "get_markets",
        lambda **k: _fail(ProviderError("both down")),
    )
    r = client.get("/api/prediction-markets/search")
    assert r.status_code == 502


def test_search_bad_platform_404(client):
    r = client.get("/api/prediction-markets/search?platform=betfair")
    assert r.status_code == 404


# --- GET /{platform}/{market_id} ---------------------------------------------


def test_market_detail_ok(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.prediction_markets,
        "get_market",
        lambda platform, market_id: _ok(_MARKET, symbol=f"{platform}:{market_id}"),
    )
    r = client.get("/api/prediction-markets/polymarket/512329")
    assert r.status_code == 200
    assert r.json()["market"]["question"].startswith("Will the Fed")


def test_market_detail_not_found_404(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.prediction_markets,
        "get_market",
        lambda platform, market_id: _fail(SymbolNotFoundError("no such market")),
    )
    r = client.get("/api/prediction-markets/polymarket/nope")
    assert r.status_code == 404


def test_market_detail_timeout_504(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.prediction_markets,
        "get_market",
        lambda platform, market_id: _fail(ProviderTimeoutError("slow")),
    )
    r = client.get("/api/prediction-markets/kalshi/KXABC")
    assert r.status_code == 504


def test_market_detail_bad_platform_404(client):
    r = client.get("/api/prediction-markets/betfair/123")
    assert r.status_code == 404


# --- GET /arbitrage -----------------------------------------------------------


def test_arbitrage_latest_scan(client, monkeypatch):
    monkeypatch.setattr(
        pm_routes.market_cache, "get_latest_arbitrage_scan", lambda: [_ARB_ROW]
    )
    r = client.get("/api/prediction-markets/arbitrage")
    assert r.status_code == 200
    body = r.json()
    assert body["opportunities"][0]["profit_pct"] == 6.0


def test_arbitrage_empty(client, monkeypatch):
    monkeypatch.setattr(pm_routes.market_cache, "get_latest_arbitrage_scan", lambda: [])
    r = client.get("/api/prediction-markets/arbitrage")
    assert r.status_code == 200
    assert r.json()["opportunities"] == []


# --- POST /arbitrage/scan -----------------------------------------------------


def test_arbitrage_scan_triggers_fresh(client, monkeypatch):
    scan = {
        "opportunities": [_ARB_ROW],
        "scanned": {"polymarket": 5, "kalshi": 3},
        "message": "ok",
    }
    monkeypatch.setattr(
        pm_routes.prediction_arbitrage, "run_arbitrage_scan", lambda: scan
    )
    r = client.post("/api/prediction-markets/arbitrage/scan")
    assert r.status_code == 200
    assert r.json()["opportunities"][0]["is_actionable"] is True
    assert r.json()["scanned"]["polymarket"] == 5

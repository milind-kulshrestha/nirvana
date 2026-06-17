"""Tests for the live data-binding vocabulary (``app/lib/bindings.py``).

A binding is a declarative reference inside an artifact (research metric or
view block) that resolves through the market_data orchestrator at render time:

    {"source": "fundamentals", "symbol": "AAPL", "field": "pe_ratio"}

Covers:
- ``validate_binding`` shape matrix (pure, no provider imports).
- ``resolve_binding`` dispatch, envelope passthrough, field extraction,
  and error envelopes (never raises).
- ``resolve_bindings`` batch ordering.
"""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# validate_binding
# ---------------------------------------------------------------------------


def test_validate_binding_accepts_minimal_quote():
    from app.lib.bindings import validate_binding

    assert validate_binding({"source": "quote", "symbol": "AAPL"}) is None


def test_validate_binding_accepts_field_and_params():
    from app.lib.bindings import validate_binding

    assert (
        validate_binding(
            {"source": "fundamentals", "symbol": "AAPL", "field": "pe_ratio"}
        )
        is None
    )
    assert (
        validate_binding({"source": "history", "symbol": "MSFT", "months": 12}) is None
    )
    assert validate_binding({"source": "ohlcv", "symbol": "NVDA", "days": 90}) is None


def test_validate_binding_rejects_non_dict():
    from app.lib.bindings import validate_binding

    assert validate_binding("quote:AAPL") is not None
    assert validate_binding(None) is not None
    assert validate_binding(["quote", "AAPL"]) is not None


def test_validate_binding_rejects_unknown_source():
    from app.lib.bindings import validate_binding

    err = validate_binding({"source": "astrology", "symbol": "AAPL"})
    assert err is not None
    assert "astrology" in err


def test_validate_binding_rejects_missing_or_empty_symbol():
    from app.lib.bindings import validate_binding

    assert validate_binding({"source": "quote"}) is not None
    assert validate_binding({"source": "quote", "symbol": ""}) is not None
    assert validate_binding({"source": "quote", "symbol": 42}) is not None


def test_validate_binding_rejects_unknown_param():
    from app.lib.bindings import validate_binding

    # ``days`` belongs to ohlcv, not quote.
    err = validate_binding({"source": "quote", "symbol": "AAPL", "days": 30})
    assert err is not None
    assert "days" in err


def test_validate_binding_rejects_non_string_field():
    from app.lib.bindings import validate_binding

    assert (
        validate_binding({"source": "quote", "symbol": "AAPL", "field": 7}) is not None
    )


def test_validate_binding_rejects_bool_for_int_param():
    """bool is an int subclass; JSON booleans must not pass int validation."""
    from app.lib.bindings import validate_binding

    err = validate_binding({"source": "history", "symbol": "AAPL", "months": True})
    assert err is not None
    assert "months" in err

    err = validate_binding({"source": "ohlcv", "symbol": "AAPL", "days": False})
    assert err is not None
    assert "days" in err


def test_validate_binding_rejects_non_positive_int_param():
    """months/days are window sizes; zero or negative is meaningless."""
    from app.lib.bindings import validate_binding

    assert (
        validate_binding({"source": "history", "symbol": "AAPL", "months": 0})
        is not None
    )
    assert (
        validate_binding({"source": "history", "symbol": "AAPL", "months": -3})
        is not None
    )
    assert (
        validate_binding({"source": "ohlcv", "symbol": "AAPL", "days": 0}) is not None
    )
    assert (
        validate_binding({"source": "ohlcv", "symbol": "AAPL", "days": -1}) is not None
    )


def test_every_declared_source_maps_to_market_data_fn():
    """Each entry in BINDING_SOURCES must name a real market_data function."""
    from app.lib import market_data
    from app.lib.bindings import BINDING_SOURCES

    for source, spec in BINDING_SOURCES.items():
        assert hasattr(market_data, spec.fn_name), (
            f"binding source {source!r} points at missing market_data.{spec.fn_name}"
        )


# ---------------------------------------------------------------------------
# resolve_binding
# ---------------------------------------------------------------------------


def _envelope(data, symbol="AAPL", **meta):
    return {
        "data": data,
        "meta": {"symbol": symbol, "source": "test", "is_stale": False, **meta},
    }


def test_resolve_binding_passes_envelope_through(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    monkeypatch.setattr(
        market_data, "get_quote", lambda symbol: _envelope({"price": 234.5}, symbol)
    )

    out = resolve_binding({"source": "quote", "symbol": "AAPL"})

    assert out["data"] == {"price": 234.5}
    assert out["meta"]["symbol"] == "AAPL"


def test_resolve_binding_forwards_params(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    seen = {}

    def fake_history(symbol, months=6):
        seen["symbol"], seen["months"] = symbol, months
        return _envelope([{"date": "2026-01-02", "close": 1.0}], symbol)

    monkeypatch.setattr(market_data, "get_history", fake_history)

    resolve_binding({"source": "history", "symbol": "MSFT", "months": 12})

    assert seen == {"symbol": "MSFT", "months": 12}


def test_resolve_binding_extracts_field(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    monkeypatch.setattr(
        market_data,
        "get_fundamentals",
        lambda symbol: _envelope({"pe_ratio": 31.2, "market_cap": 3.4e12}, symbol),
    )

    out = resolve_binding(
        {"source": "fundamentals", "symbol": "AAPL", "field": "pe_ratio"}
    )

    assert out["data"] == 31.2
    assert out["meta"]["field"] == "pe_ratio"


def test_resolve_binding_missing_field_yields_error_envelope(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    monkeypatch.setattr(
        market_data, "get_fundamentals", lambda symbol: _envelope({"pe_ratio": 31.2})
    )

    out = resolve_binding({"source": "fundamentals", "symbol": "AAPL", "field": "nope"})

    assert out["data"] is None
    assert "nope" in out["meta"]["error"]


def test_resolve_binding_field_on_non_mapping_yields_error_envelope(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    monkeypatch.setattr(market_data, "get_ma_200", lambda symbol: _envelope(187.32))

    out = resolve_binding({"source": "ma_200", "symbol": "AAPL", "field": "x"})

    assert out["data"] is None
    assert out["meta"].get("error")


def test_resolve_binding_invalid_binding_yields_error_envelope():
    from app.lib.bindings import resolve_binding

    out = resolve_binding({"source": "astrology", "symbol": "AAPL"})

    assert out["data"] is None
    assert "astrology" in out["meta"]["error"]


def test_resolve_binding_never_raises(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_binding

    def boom(symbol):
        raise RuntimeError("provider exploded")

    monkeypatch.setattr(market_data, "get_quote", boom)

    out = resolve_binding({"source": "quote", "symbol": "AAPL"})

    assert out["data"] is None
    assert "provider exploded" in out["meta"]["error"]


# ---------------------------------------------------------------------------
# resolve_bindings (batch)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_bindings_preserves_order(monkeypatch):
    from app.lib import market_data
    from app.lib.bindings import resolve_bindings

    monkeypatch.setattr(
        market_data,
        "get_quote",
        lambda symbol: _envelope({"price": f"{symbol}-price"}, symbol),
    )

    out = await resolve_bindings(
        [
            {"source": "quote", "symbol": "AAPL"},
            {"source": "bogus", "symbol": "AAPL"},
            {"source": "quote", "symbol": "MSFT"},
        ]
    )

    assert len(out) == 3
    assert out[0]["data"] == {"price": "AAPL-price"}
    assert out[1]["data"] is None and out[1]["meta"].get("error")
    assert out[2]["data"] == {"price": "MSFT-price"}


@pytest.mark.asyncio
async def test_resolve_bindings_empty_list():
    from app.lib.bindings import resolve_bindings

    assert await resolve_bindings([]) == []


# ---------------------------------------------------------------------------
# POST /api/bindings/resolve
# ---------------------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.database import get_db
    from app.models.user import User
    from app.routes import bindings as bindings_routes
    from app.routes.auth import get_current_user

    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: User(
        id=1, email="test@test.com", password_hash="x"
    )
    app.include_router(bindings_routes.router, prefix="/api/bindings")
    return TestClient(app)


def test_resolve_route_returns_index_aligned_envelopes(client, monkeypatch):
    from app.lib import market_data

    monkeypatch.setattr(
        market_data, "get_quote", lambda symbol: _envelope({"price": 1.0}, symbol)
    )

    resp = client.post(
        "/api/bindings/resolve",
        json={
            "bindings": [
                {"source": "quote", "symbol": "AAPL"},
                {"source": "astrology", "symbol": "AAPL"},
            ]
        },
    )

    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) == 2
    assert results[0]["data"] == {"price": 1.0}
    assert results[1]["data"] is None
    assert "astrology" in results[1]["meta"]["error"]


def test_resolve_route_caps_batch_size(client):
    many = [{"source": "quote", "symbol": "AAPL"}] * 51
    resp = client.post("/api/bindings/resolve", json={"bindings": many})
    assert resp.status_code == 422


def test_resolve_route_requires_bindings_key(client):
    resp = client.post("/api/bindings/resolve", json={})
    assert resp.status_code == 422

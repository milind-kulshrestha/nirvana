"""get_technicals + composite get_stock_metrics tool (#190).

Technicals math is pinned at the compute layer (test_compute.py); here we prove
the wiring: get_technicals warms OHLCV then computes via compute.*, caches the
result under {SYM}:technicals (TTL cache-hit = no recompute), and the composite
handler assembles {performance, technicals, valuation} with `sections` trimming.
"""

from __future__ import annotations

import asyncio
import math

import pytest

from app.lib import market_data, compute
from app.lib.providers import registry as registry_mod
from app.lib.agent import builtin_tools
from app.lib.agent.tool_protocol import ToolContext


# --- helpers ---------------------------------------------------------------


def _ohlc_rows(closes):
    """daily_prices-shaped OHLCV rows from a close series (±1% high/low band)."""
    return [
        {
            "date": f"2025-{i % 12 + 1:02d}-{i % 28 + 1:02d}",
            "open": c,
            "high": c * 1.01,
            "low": c * 0.99,
            "close": c,
            "volume": 1000,
        }
        for i, c in enumerate(closes)
    ]


class _FakeProvider:
    def __init__(self, rows):
        self._rows = rows
        self.ohlcv_calls = 0

    def get_ohlcv(self, symbol, days=365):
        self.ohlcv_calls += 1
        return self._rows


@pytest.fixture
def fake_ohlcv(monkeypatch):
    """Install a fake ohlcv provider, an empty (thin) history cache, and a
    dict-backed quote cache so the {SYM}:technicals TTL path is real.

    Returns a callable: fake_ohlcv(closes) -> the provider (has .ohlcv_calls).
    """

    def _install(closes):
        prov = _FakeProvider(_ohlc_rows(closes))
        fake = registry_mod.ProviderRegistry(
            providers={"yf": prov}, chains={"ohlcv": ["yf"]}
        )
        monkeypatch.setattr(registry_mod, "_registry", fake)
        # daily_prices empty -> get_ohlcv always walks the chain (warm)
        monkeypatch.setattr(
            market_data.market_cache, "get_cached_history", lambda *a, **k: None
        )
        monkeypatch.setattr(
            market_data.market_cache, "cache_history", lambda *a, **k: None
        )
        # real (dict-backed) quote cache for the technicals TTL guard
        store: dict = {}
        monkeypatch.setattr(
            market_data.market_cache, "get_cached_quote", lambda k: store.get(k)
        )
        monkeypatch.setattr(
            market_data.market_cache,
            "cache_quote",
            lambda k, d: store.__setitem__(k, d),
        )
        monkeypatch.setattr(
            market_data.market_cache, "get_quote_fetched_at", lambda k: None
        )
        return prov

    return _install


@pytest.fixture
def ctx():
    from unittest.mock import MagicMock

    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


def _env(data, source="yfinance"):
    return {
        "data": data,
        "meta": {"source": source, "symbol": "AAPL", "is_stale": False},
    }


# --- get_technicals --------------------------------------------------------


def test_get_technicals_matches_compute(fake_ohlcv):
    closes = [100 + math.sin(i / 5) * 5 + i * 0.1 for i in range(260)]
    prov = fake_ohlcv(closes)

    d = market_data.get_technicals("AAPL")["data"]

    assert d["rsi_14"] == pytest.approx(compute.rsi(closes, 14))
    assert d["vol_30d"] == pytest.approx(compute.annualized_vol(closes, window=30))
    assert d["dist_ma200"] == pytest.approx(
        compute.pct_from(closes[-1], compute.sma(closes, 200))
    )
    assert d["high_52w_pct"] == pytest.approx(
        compute.pct_from(closes[-1], max(closes[-252:]))
    )
    atr = compute.atr(
        [c * 1.01 for c in closes], [c * 0.99 for c in closes], closes, 14
    )
    assert d["atr_pct"] == pytest.approx(atr / closes[-1] * 100)
    assert prov.ohlcv_calls == 1


def test_get_technicals_ttl_cache_hit(fake_ohlcv):
    closes = [100 + i * 0.1 for i in range(260)]
    prov = fake_ohlcv(closes)

    market_data.get_technicals("AAPL")
    env2 = market_data.get_technicals("AAPL")  # within TTL

    assert env2["meta"]["source"] == "cache"
    assert prov.ohlcv_calls == 1  # second call served from cache, no recompute


def test_get_technicals_thin_cache_warms_provider(fake_ohlcv):
    # daily_prices empty (get_cached_history -> None): technicals must still
    # resolve by warming the provider chain on demand (AC #6).
    closes = [100 + i * 0.1 for i in range(260)]
    prov = fake_ohlcv(closes)

    d = market_data.get_technicals("THIN")["data"]

    assert d["rsi_14"] is not None
    assert prov.ohlcv_calls == 1


# --- composite get_stock_metrics tool --------------------------------------


def _stub_sections(monkeypatch):
    monkeypatch.setattr(
        market_data, "get_performance", lambda s: _env({"return_1m": 5.0}, "yfinance")
    )
    monkeypatch.setattr(
        market_data, "get_technicals", lambda s: _env({"rsi_14": 55.0}, "cache")
    )
    monkeypatch.setattr(
        market_data,
        "get_fundamentals",
        lambda s: _env(
            {"pe_ratio": 30.0, "market_cap": 1e12, "dividend_yield": 0.005, "roe": 0.4}
        ),
    )


def test_stock_metrics_composite_shape(monkeypatch, ctx):
    _stub_sections(monkeypatch)

    out = asyncio.run(
        builtin_tools.handle_get_stock_metrics({"symbol": "aapl"}, ctx)
    ).output
    data = out["data"]

    assert set(data) >= {"performance", "technicals", "valuation"}
    assert data["performance"] == {"return_1m": 5.0}
    assert data["technicals"] == {"rsi_14": 55.0}
    # valuation is the slim pe/mktcap/div_yield subset (roe dropped)
    assert data["valuation"] == {"pe": 30.0, "mktcap": 1e12, "div_yield": 0.005}
    # meta inherits the performance envelope's provenance
    assert out["meta"]["source"] == "yfinance"


def test_stock_metrics_sections_trim(monkeypatch, ctx):
    _stub_sections(monkeypatch)

    out = asyncio.run(
        builtin_tools.handle_get_stock_metrics(
            {"symbol": "AAPL", "sections": ["technicals"]}, ctx
        )
    ).output
    data = out["data"]

    assert "technicals" in data
    assert "performance" not in data
    assert "valuation" not in data


# --- get_financial_ratios fully removed (AC #5) ----------------------------


def test_get_financial_ratios_fully_removed():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tools import TOOL_DEFINITIONS
    from app.lib.agent import prompts

    reg = build_builtin_registry()
    assert "get_financial_ratios" not in reg.names
    # get_stock_metrics folded into the stocks composite as the `metrics` op (#220);
    # the capability lives on, the standalone tool does not.
    assert "get_stock_metrics" not in reg.names
    enum = reg.get("stocks").input_schema["properties"]["operation"]["enum"]
    assert "metrics" in enum
    assert all(d["name"] != "get_financial_ratios" for d in TOOL_DEFINITIONS)
    assert "get_financial_ratios" not in prompts.TOOL_PROSE
    # no dangling cross-reference in any tool description
    assert not any("get_financial_ratios" in v for v in prompts.TOOL_PROSE.values())

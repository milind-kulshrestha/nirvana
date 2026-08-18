"""market_data orchestrator — fallback, caching, envelope wrapping invariant."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import patch

import pytest

from app.lib import market_data
from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)
from app.lib.providers import registry as registry_mod


class _FakeProvider:
    """Configurable provider double; one instance per test scenario."""

    def __init__(self, name: str, behavior: dict | None = None):
        self.name = name
        self.behavior = behavior or {}
        self.calls: list[tuple[str, str]] = []  # (op, symbol)

    def _maybe_raise_or_return(self, op: str, symbol: str) -> Any:
        self.calls.append((op, symbol))
        outcome = self.behavior.get(op, "default")
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            return outcome(symbol)
        return outcome

    def get_quote(self, symbol):
        return self._maybe_raise_or_return("quote", symbol)

    def get_history(self, symbol, months=6):
        return self._maybe_raise_or_return("history", symbol)

    def get_ohlcv(self, symbol, days=365):
        return self._maybe_raise_or_return("ohlcv", symbol)

    def get_ma_200(self, symbol):
        return self._maybe_raise_or_return("ma_200", symbol)

    def get_performance(self, symbol):
        return self._maybe_raise_or_return("performance", symbol)

    def get_fundamentals(self, symbol):
        return self._maybe_raise_or_return("fundamentals", symbol)

    def get_earnings(self, symbol):
        return self._maybe_raise_or_return("earnings", symbol)

    def get_insider_trading(self, symbol):
        return self._maybe_raise_or_return("insider_trading", symbol)


@pytest.fixture
def fake_registry():
    """Install a fake registry; yield (set_chain, set_provider) configurators.

    Tests configure providers and per-op chains, then call market_data functions.
    """
    providers: dict[str, _FakeProvider] = {}
    chains: dict[str, list[str]] = {}

    def set_provider(name: str, behavior: dict | None = None) -> _FakeProvider:
        p = _FakeProvider(name, behavior=behavior)
        providers[name] = p
        return p

    def set_chain(op: str, names: list[str]) -> None:
        chains[op] = names

    fake = registry_mod.ProviderRegistry(providers=providers, chains=chains)

    # Patch the singleton so market_data._walk_chain sees this registry.
    original = registry_mod._registry
    registry_mod._registry = fake
    try:
        yield set_provider, set_chain
    finally:
        registry_mod._registry = original


@pytest.fixture(autouse=True)
def stub_cache(monkeypatch):
    """Disable cache for all orchestrator tests so we exercise the chain."""
    monkeypatch.setattr(
        market_data.market_cache, "get_cached_quote", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        market_data.market_cache, "get_quote_fetched_at", lambda *a, **kw: None
    )
    monkeypatch.setattr(market_data.market_cache, "cache_quote", lambda *a, **kw: None)
    monkeypatch.setattr(
        market_data.market_cache, "get_cached_history", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        market_data.market_cache, "cache_history", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        market_data.market_cache, "get_cached_fundamentals", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        market_data.market_cache, "get_fundamentals_fetched_at", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        market_data.market_cache, "cache_fundamentals", lambda *a, **kw: None
    )


# ---------------------------------------------------------------------------
# Envelope wrapping invariant
# ---------------------------------------------------------------------------


class TestEnvelopeInvariant:
    def test_success_path_returns_envelope(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider(
            "yfinance",
            behavior={
                "quote": {
                    "price": 150.0,
                    "change": 1.0,
                    "change_percent": 0.5,
                    "volume": 1000,
                }
            },
        )
        set_chain("quote", ["yfinance"])

        env = market_data.get_quote("AAPL")
        assert "data" in env and "meta" in env
        assert env["data"]["price"] == 150.0
        assert env["meta"]["source"] == "yfinance"
        assert env["meta"]["is_stale"] is False
        assert "error" not in env["meta"]

    def test_failure_path_returns_envelope_with_error(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider("yfinance", behavior={"quote": SymbolNotFoundError("nope")})
        set_chain("quote", ["yfinance"])

        env = market_data.get_quote("BAD")
        assert env["data"] is None
        assert env["meta"]["source"] == "unavailable"
        assert env["meta"]["is_stale"] is True
        assert env["meta"]["error_class"] == "SymbolNotFoundError"
        assert env["meta"]["error"] == "nope"


# ---------------------------------------------------------------------------
# Fallback behavior
# ---------------------------------------------------------------------------


class TestFallback:
    def test_provider_error_falls_through_to_next(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider("primary", behavior={"quote": ProviderTimeoutError("slow")})
        set_provider(
            "backup",
            behavior={
                "quote": {"price": 100.0, "change": 0, "change_percent": 0, "volume": 0}
            },
        )
        set_chain("quote", ["primary", "backup"])

        env = market_data.get_quote("AAPL")
        assert env["data"]["price"] == 100.0
        assert env["meta"]["source"] == "backup"

    def test_empty_result_triggers_fallback(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider("primary", behavior={"history": []})
        set_provider(
            "backup", behavior={"history": [{"date": "2026-01-01", "close": 100.0}]}
        )
        set_chain("history", ["primary", "backup"])

        env = market_data.get_history("AAPL")
        assert env["data"] == [{"date": "2026-01-01", "close": 100.0}]
        assert env["meta"]["source"] == "backup"

    def test_all_providers_fail_yields_failure_envelope(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider("a", behavior={"quote": ProviderTimeoutError("a")})
        set_provider("b", behavior={"quote": ProviderError("b")})
        set_chain("quote", ["a", "b"])

        env = market_data.get_quote("AAPL")
        assert env["data"] is None
        assert env["meta"]["error_class"] == "ProviderError"

    def test_unknown_provider_in_chain_skipped(self, fake_registry):
        set_provider, set_chain = fake_registry
        set_provider(
            "real",
            behavior={
                "quote": {"price": 1.0, "change": 0, "change_percent": 0, "volume": 0}
            },
        )
        # "ghost" is not registered; orchestrator should skip and use "real".
        set_chain("quote", ["ghost", "real"])

        env = market_data.get_quote("AAPL")
        assert env["data"]["price"] == 1.0
        assert env["meta"]["source"] == "real"


# ---------------------------------------------------------------------------
# Structured logging
# ---------------------------------------------------------------------------


class TestStructuredLogging:
    def test_attempt_logged_with_documented_fields(self, fake_registry, caplog):
        set_provider, set_chain = fake_registry
        set_provider(
            "p",
            behavior={
                "quote": {"price": 1.0, "change": 0, "change_percent": 0, "volume": 0}
            },
        )
        set_chain("quote", ["p"])

        with caplog.at_level(logging.INFO, logger="app.lib.market_data"):
            market_data.get_quote("AAPL")

        records = [r for r in caplog.records if r.message == "provider_attempt"]
        assert len(records) == 1
        rec = records[0]
        assert rec.provider == "p"
        assert rec.op == "quote"
        assert rec.symbol == "AAPL"
        assert rec.outcome == "ok"
        assert isinstance(rec.latency_ms, int)

    def test_error_attempt_logs_reason(self, fake_registry, caplog):
        set_provider, set_chain = fake_registry
        set_provider("a", behavior={"quote": ProviderTimeoutError("slow")})
        set_provider(
            "b",
            behavior={
                "quote": {"price": 1.0, "change": 0, "change_percent": 0, "volume": 0}
            },
        )
        set_chain("quote", ["a", "b"])

        with caplog.at_level(logging.INFO, logger="app.lib.market_data"):
            market_data.get_quote("AAPL")

        attempts = [r for r in caplog.records if r.message == "provider_attempt"]
        assert len(attempts) == 2
        assert attempts[0].outcome == "error"
        assert attempts[0].reason == "ProviderTimeoutError"
        assert attempts[1].outcome == "ok"


# ---------------------------------------------------------------------------
# Insider-trading SymbolNotFound is benign (returns empty list, not failure envelope)
# ---------------------------------------------------------------------------


class TestInsiderTradingEmpty:
    def test_symbol_not_found_returns_empty_list_envelope(self, fake_registry):
        set_provider, set_chain = fake_registry
        # Provider returns empty list; orchestrator's chain-walk treats empty as
        # SymbolNotFoundError (fallback signal). With no further provider in
        # chain, get_insider_trading turns this into a clean empty-list envelope.
        set_provider("sec_edgar", behavior={"insider_trading": []})
        set_chain("insider_trading", ["sec_edgar"])

        env = market_data.get_insider_trading("AAPL")
        assert env["data"] == []
        assert env["meta"]["source"] == "sec_edgar"
        assert "error" not in env["meta"]


# ---------------------------------------------------------------------------
# Fundamentals carry next-filing expiry (#262)
# ---------------------------------------------------------------------------


class TestFundamentalsExpiry:
    def test_expires_at_set_from_next_filing_date(self, fake_registry, monkeypatch):
        set_provider, set_chain = fake_registry
        set_provider("fmp", behavior={"fundamentals": {"eps": 6.0}})
        set_chain("fundamentals", ["fmp"])
        monkeypatch.setattr(
            market_data.calendar_service,
            "_earnings_date_for",
            lambda sym: {"date": "2099-01-15"},
        )

        env = market_data.get_fundamentals("AAPL")
        assert env["data"] == {"eps": 6.0}
        # Next filing far in the future -> fresh, expires_at populated.
        assert env["meta"]["expires_at"] == "2099-01-15T00:00:00+00:00"
        assert env["meta"]["is_stale"] is False

    def test_past_filing_date_is_stale_within_ttl(self, fake_registry, monkeypatch):
        set_provider, set_chain = fake_registry
        set_provider("fmp", behavior={"fundamentals": {"eps": 6.0}})
        set_chain("fundamentals", ["fmp"])
        monkeypatch.setattr(
            market_data.calendar_service,
            "_earnings_date_for",
            lambda sym: {"date": "2000-01-15"},
        )

        env = market_data.get_fundamentals("AAPL")
        # Just fetched (fresh vs 24h ttl) but past next-filing -> stale.
        assert env["meta"]["is_stale"] is True

    def test_no_filing_date_falls_back_to_ttl(self, fake_registry, monkeypatch):
        set_provider, set_chain = fake_registry
        set_provider("fmp", behavior={"fundamentals": {"eps": 6.0}})
        set_chain("fundamentals", ["fmp"])
        monkeypatch.setattr(
            market_data.calendar_service, "_earnings_date_for", lambda sym: None
        )

        env = market_data.get_fundamentals("AAPL")
        assert env["meta"]["expires_at"] is None
        assert env["meta"]["is_stale"] is False  # fresh by ttl

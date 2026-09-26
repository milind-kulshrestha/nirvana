"""Tests for the market-internals regime composite (issue #181).

market_data.* envelopes and the DuckDB cache are stubbed — the transform
(sub-scores, renormalized weights, stale exclusion, bands) is under test.
"""

import pytest

import app.lib.market_internals as mi


def _env(data, *, stale=False, error=None):
    meta = {
        "symbol": "X",
        "as_of": "t",
        "source": "stub",
        "ttl_seconds": 1,
        "is_stale": stale or error is not None,
    }
    if error:
        meta["error"] = error
    return {"data": data, "meta": meta}


def _closes(last, base):
    """21 closes: base 20 trading days before last."""
    return [{"date": f"d{i}", "close": base} for i in range(20)] + [
        {"date": "d20", "close": last}
    ]


@pytest.fixture
def market(monkeypatch):
    """Default: every input fresh. VIX 23.5 -> 50; SPX +5% -> 75; IXIC -5% -> 25;
    TNX +25bp -> 25; breadth 3/4 above -> 75."""
    quotes = {
        "^VIX": 23.5,
        "^GSPC": 105.0,
        "^IXIC": 95.0,
        "^TNX": 4.50,
        "AAA": 110.0,
        "BBB": 110.0,
        "CCC": 110.0,
        "DDD": 90.0,
    }
    mas = {
        "^GSPC": 100.0,
        "^IXIC": 100.0,
        "AAA": 100.0,
        "BBB": 100.0,
        "CCC": 100.0,
        "DDD": 100.0,
    }
    state = {
        "quote": {s: _env({"price": p}) for s, p in quotes.items()},
        "ma": {s: _env(m) for s, m in mas.items()},
        "history": {"^TNX": _env(_closes(4.50, 4.25))},
        "cache": {},
    }
    monkeypatch.setattr(mi.market_data, "get_quote", lambda s: state["quote"][s])
    monkeypatch.setattr(mi.market_data, "get_ma_200", lambda s: state["ma"][s])
    monkeypatch.setattr(
        mi.market_data, "get_history", lambda s, months=6: state["history"][s]
    )
    monkeypatch.setattr(
        mi.market_cache, "get_cached_quote", lambda k: state["cache"].get(k)
    )
    monkeypatch.setattr(
        mi.market_cache, "cache_quote", lambda k, d: state["cache"].__setitem__(k, d)
    )
    monkeypatch.setattr(mi, "load_config", lambda: mi.DEFAULT_CONFIG)
    return state


WATCH = ["AAA", "BBB", "CCC", "DDD"]


def _by_key(result):
    return {c["key"]: c for c in result["components"]}


def test_schema_a_shape_and_known_score(market):
    r = mi.compute_regime(WATCH)
    assert set(r) == {"as_of", "regime", "score", "components", "meta"}
    assert r["meta"]["provider"] == "computed"
    assert r["meta"]["inputs_stale"] == []
    assert "fetched_at" in r["meta"]
    for c in r["components"]:
        assert set(c) == {"key", "label", "value", "contribution", "stale"}
    # (30*50 + 25*75 + 20*75 + 15*25 + 10*25) / 100 = 55
    assert r["score"] == 55
    assert r["regime"] == "neutral"
    comps = _by_key(r)
    assert comps["vix"]["value"] == 23.5
    assert comps["trend_spx"]["value"] == pytest.approx(0.05)
    assert comps["rates_10y"]["value"] == pytest.approx(25.0)
    assert comps["breadth"]["value"] == 0.75
    # contribution = weight_share * (sub - 50), rounded
    assert comps["trend_spx"]["contribution"] == 6  # 0.25 * 25
    assert comps["trend_ixic"]["contribution"] == -4  # 0.15 * -25
    assert comps["vix"]["contribution"] == 0


def test_stale_component_excluded_and_weights_renormalized(market):
    market["quote"]["^VIX"] = _env(None, error="down")
    r = mi.compute_regime(WATCH)
    comps = _by_key(r)
    assert comps["vix"]["stale"] is True
    assert comps["vix"]["contribution"] is None
    assert r["meta"]["inputs_stale"] == ["vix"]
    # (25*75 + 20*75 + 15*25 + 10*25) / 70 = 57.14 -> 57
    assert r["score"] == 57
    assert comps["trend_spx"]["contribution"] == round(25 / 70 * 25)


def test_is_stale_envelope_counts_as_stale(market):
    market["ma"]["^IXIC"] = _env(100.0, stale=True)
    r = mi.compute_regime(WATCH)
    assert r["meta"]["inputs_stale"] == ["trend_ixic"]


def test_all_stale_is_neutral_with_null_score(market):
    for s in market["quote"]:
        market["quote"][s] = _env(None, error="down")
    r = mi.compute_regime(WATCH)
    assert r["regime"] == "neutral"
    assert r["score"] is None
    assert sorted(r["meta"]["inputs_stale"]) == sorted(mi.DEFAULT_CONFIG["weights"])
    assert all(c["stale"] and c["contribution"] is None for c in r["components"])


def test_breadth_drops_stale_symbols_and_needs_three(market):
    market["ma"]["DDD"] = _env(None, error="404")
    r = mi.compute_regime(WATCH)
    assert _by_key(r)["breadth"]["value"] == 1.0  # 3/3, DDD dropped both sides
    market["ma"]["CCC"] = _env(None, error="404")
    r = mi.compute_regime(WATCH)
    assert _by_key(r)["breadth"]["stale"] is True


def test_rates_needs_21_closes(market):
    market["history"]["^TNX"] = _env(_closes(4.5, 4.25)[-5:])
    r = mi.compute_regime(WATCH)
    assert "rates_10y" in r["meta"]["inputs_stale"]


def test_bands_and_clamping(market):
    market["quote"]["^VIX"] = _env({"price": 5.0})  # clamps to 100
    market["quote"]["^GSPC"] = _env({"price": 150.0})  # +50% clamps to 100
    market["quote"]["^IXIC"] = _env({"price": 150.0})
    r = mi.compute_regime(WATCH)
    assert r["regime"] == "risk-on"
    for s in ("^VIX", "^GSPC", "^IXIC"):
        market["quote"][s] = _env({"price": 60.0 if s == "^VIX" else 50.0})
    market["history"]["^TNX"] = _env(_closes(5.5, 4.5))
    market["quote"]["^TNX"] = _env({"price": 5.5})  # +100bp clamps to 0
    market["quote"]["DDD"] = _env({"price": 90.0})
    for s in ("AAA", "BBB", "CCC"):
        market["quote"][s] = _env({"price": 90.0})
    r = mi.compute_regime(WATCH)
    assert r["score"] == 0
    assert r["regime"] == "risk-off"


def test_result_cached_and_reused(market):
    first = mi.compute_regime(WATCH, cache_key="k")
    market["quote"]["^VIX"] = _env(None, error="down")
    assert mi.compute_regime(WATCH, cache_key="k") == first


def test_config_resolution_env_then_file_then_default(monkeypatch, tmp_path):
    f = tmp_path / "market_internals.json"
    monkeypatch.setattr(mi, "CONFIG_PATH", f)
    monkeypatch.delenv("NIRVANA_MARKET_INTERNALS", raising=False)
    assert mi.load_config() == mi.DEFAULT_CONFIG
    f.write_text('{"weights": {"vix": 99}}')
    assert mi.load_config()["weights"]["vix"] == 99
    assert mi.load_config()["weights"]["breadth"] == 20
    monkeypatch.setenv("NIRVANA_MARKET_INTERNALS", '{"weights": {"vix": 1}}')
    assert mi.load_config()["weights"]["vix"] == 1


# --- agent tool (get_market_internals) ---------------------------------------


@pytest.fixture
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base
    from app.models.user import User
    from app.models.watchlist import Watchlist
    from app.models.watchlist_item import WatchlistItem

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.add(User(id=2, email="other@x", password_hash="x"))
    session.add(Watchlist(id=1, user_id=1, name="a"))
    session.add(Watchlist(id=2, user_id=1, name="b"))
    session.add(Watchlist(id=3, user_id=2, name="c"))
    for wl, sym in [(1, "AAA"), (1, "BBB"), (2, "AAA"), (2, "CCC"), (3, "ZZZ")]:
        session.add(WatchlistItem(watchlist_id=wl, symbol=sym))
    session.commit()
    yield session
    session.close()


@pytest.mark.asyncio
async def test_tool_returns_schema_a_for_users_watchlist(market, db):
    from app.lib.agent.builtin_tools import handle_get_market_internals
    from app.lib.agent.result_models import BUILTIN_RESULT_MODELS
    from app.lib.agent.tool_protocol import ToolContext

    result = await handle_get_market_internals({}, ToolContext(db=db, user_id=1))
    assert result.error is None
    BUILTIN_RESULT_MODELS["get_market_internals"].model_validate(result.output)
    # breadth over AAA/BBB/CCC (deduped, user 1 only): all 110 > 100
    assert _by_key(result.output)["breadth"]["value"] == 1.0
    assert "__regime__:1" in market["cache"]


def test_tool_registered_read():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tool_protocol import ToolClassification

    tool = build_builtin_registry().get("get_market_internals")
    assert tool.classification == ToolClassification.READ

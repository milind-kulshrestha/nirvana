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


def test_trend_skips_ma200_when_quote_missing(monkeypatch):
    """Short-circuit _trend when price is unavailable to avoid wasted 200DMA fetches."""
    ma_calls = []
    monkeypatch.setattr(
        mi.market_data,
        "get_quote",
        lambda sym: {"data": None, "meta": {"error": "not found"}},
    )
    monkeypatch.setattr(
        mi.market_data,
        "get_ma_200",
        lambda sym: ma_calls.append(sym) or {"data": 100.0, "meta": {}},
    )
    assert mi._trend("MAFSMKX94") is None
    assert ma_calls == []


@pytest.mark.asyncio
async def test_handle_get_market_internals_does_not_block_event_loop(monkeypatch, db):
    """C224: heavy regime computation runs off the event loop so sibling coroutines proceed."""
    import asyncio
    import time
    from app.lib.agent.builtin_tools import handle_get_market_internals
    from app.lib.agent.tool_protocol import ToolContext

    finished = False

    def slow_compute(symbols, cache_key=None):
        nonlocal finished
        time.sleep(0.15)
        finished = True
        return {
            "as_of": "2026-12-30T00:00:00+00:00",
            "regime": "neutral",
            "score": 50,
            "components": [],
            "meta": {"provider": "computed", "fetched_at": "2026-12-30T00:00:00+00:00", "inputs_stale": []},
        }

    monkeypatch.setattr(mi, "compute_regime", slow_compute)

    ticks_during = 0

    async def ticker():
        nonlocal ticks_during
        for _ in range(5):
            await asyncio.sleep(0.02)
            if not finished:
                ticks_during += 1

    res, _ = await asyncio.gather(
        handle_get_market_internals({}, ToolContext(db=db, user_id=1)),
        ticker(),
    )
    assert res.error is None
    assert ticks_during > 0, "handle_get_market_internals blocked the event loop"


@pytest.mark.asyncio
async def test_handle_get_portfolio_does_not_block_event_loop_and_fetches_quotes_concurrently(monkeypatch, db):
    """C224: get_portfolio runs off the event loop and parallelizes per-symbol quote lookups."""
    import asyncio
    import time
    from app.lib import market_data
    from app.lib.agent.builtin_tools import handle_get_portfolio
    from app.lib.agent.tool_protocol import ToolContext
    from app.models.portfolio_position import PortfolioPosition

    for sym in ("AAPL", "MSFT", "NVDA", "AMD"):
        db.add(
            PortfolioPosition(
                account_number="81960",
                account_name="Retirement",
                account_type="401k",
                symbol=sym,
                description=sym,
                position_type="",
                quantity=10.0,
                avg_cost_basis=100.0,
                cost_basis_total=1000.0,
                broker_price=110.0,
                broker_price_change=0.0,
                current_value=1100.0,
                today_gain_loss_dollar=0.0,
                today_gain_loss_pct=0.0,
                total_gain_loss_dollar=100.0,
                total_gain_loss_pct=10.0,
                percent_of_account=25.0,
            )
        )
    db.commit()

    done_count = 0

    def slow_quote(sym):
        nonlocal done_count
        time.sleep(0.12)
        done_count += 1
        return {"data": {"price": 120.0}, "meta": {}}

    monkeypatch.setattr(market_data, "get_quote", slow_quote)

    ticks_during = 0

    async def ticker():
        nonlocal ticks_during
        for _ in range(5):
            await asyncio.sleep(0.02)
            if done_count < 4:
                ticks_during += 1

    t0 = time.monotonic()
    res, _ = await asyncio.gather(
        handle_get_portfolio({}, ToolContext(db=db, user_id=1)),
        ticker(),
    )
    elapsed = time.monotonic() - t0
    assert res.error is None
    assert ticks_during > 0, "handle_get_portfolio blocked the event loop"
    # 4 quotes @ 120ms each: serial would take >=0.48s; parallel should finish well under 0.35s.
    assert elapsed < 0.35, f"portfolio quotes ran serially ({elapsed:.2f}s)"


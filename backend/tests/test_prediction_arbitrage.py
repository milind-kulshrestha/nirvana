"""prediction_arbitrage — cross-platform matching + arbitrage detection (#141)."""

from __future__ import annotations

from unittest.mock import patch

import duckdb
import pytest

from app.lib.prediction_arbitrage import (
    _similarity,
    detect_opportunities,
    match_markets,
    run_arbitrage_scan,
)


def _market(**overrides) -> dict:
    base = {
        "platform": "polymarket",
        "market_id": "1",
        "question": "Will the Fed cut rates in September?",
        "category": "Economics",
        "status": "active",
        "yes_bid": 0.60,
        "yes_ask": 0.62,
        "yes_spread": 0.02,
        "liquidity": 20000.0,
        "days_until_close": 30.0,
        "close_time": "2026-08-06T00:00:00+00:00",
    }
    base.update(overrides)
    return base


class TestSimilarity:
    def test_identical_titles_near_one(self):
        a = _market()
        b = _market(platform="kalshi", market_id="KX-1")
        assert _similarity(a, b) > 0.95

    def test_will_prefix_stripped(self):
        a = _market(question="Will the Fed cut rates in September?")
        b = _market(question="Fed cut rates in September?", category=None)
        # title component alone should be near 0.7 despite the prefix
        assert _similarity(a, b) > 0.65

    def test_related_categories_partial_credit(self):
        a = _market(category="finance")
        b = _market(category="economics")
        exact = _similarity(a, _market(category="finance"))
        related = _similarity(a, b)
        none = _similarity(a, _market(category="sports"))
        assert exact > related > none

    def test_date_proximity_decay(self):
        a = _market(days_until_close=10.0)
        near = _similarity(a, _market(days_until_close=20.0))  # 10d apart -> 0.1
        mid = _similarity(a, _market(days_until_close=70.0))  # 60d apart -> 0.05
        far = _similarity(a, _market(days_until_close=110.0))  # 100d apart -> 0
        assert near > mid > far


class TestMatchMarkets:
    def test_known_pair_matches(self):
        pm = [_market()]
        kx = [
            _market(
                platform="kalshi",
                market_id="KX-1",
                question="Fed cut rates in September?",
            )
        ]
        matches = match_markets(pm, kx)
        assert len(matches) == 1
        src, tgt, score = matches[0]
        assert src["market_id"] == "1" and tgt["market_id"] == "KX-1"
        assert score >= 0.7

    def test_unrelated_markets_do_not_match(self):
        pm = [_market()]
        kx = [
            _market(
                platform="kalshi",
                market_id="KX-9",
                question="Will BTC hit 200k this year?",
                category="crypto",
            )
        ]
        assert match_markets(pm, kx) == []

    def test_greedy_no_duplicate_targets(self):
        pm = [_market(market_id="1"), _market(market_id="2")]
        kx = [_market(platform="kalshi", market_id="KX-1")]
        matches = match_markets(pm, kx)
        assert len(matches) == 1


class TestDetectOpportunities:
    def _pair(self, a_over, b_over, similarity=0.95):
        a = _market(**a_over)
        b = _market(platform="kalshi", market_id="KX-1", **b_over)
        return [(a, b, similarity)]

    def test_direction_buy_cheap_sell_rich(self):
        # Buy YES on kalshi at 0.55, sell YES on polymarket at 0.60 -> ~9% profit
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62},
            {"yes_bid": 0.53, "yes_ask": 0.55},
        )
        opps = detect_opportunities(pairs)
        assert len(opps) == 1
        opp = opps[0]
        assert opp["buy_platform"] == "kalshi"
        assert opp["sell_platform"] == "polymarket"
        assert opp["buy_price"] == pytest.approx(0.55)
        assert opp["sell_price"] == pytest.approx(0.60)
        assert opp["profit_pct"] == pytest.approx((0.60 - 0.55) / 0.55 * 100)

    def test_reverse_direction(self):
        pairs = self._pair(
            {"yes_bid": 0.53, "yes_ask": 0.55},
            {"yes_bid": 0.60, "yes_ask": 0.62},
        )
        opps = detect_opportunities(pairs)
        assert opps[0]["buy_platform"] == "polymarket"

    def test_no_opportunity_when_prices_align(self):
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62},
            {"yes_bid": 0.60, "yes_ask": 0.62},
        )
        assert detect_opportunities(pairs) == []

    def test_fees_eat_marginal_profit(self):
        pairs = self._pair(
            {"yes_bid": 0.56, "yes_ask": 0.58},
            {"yes_bid": 0.54, "yes_ask": 0.55},
        )
        with_fees = detect_opportunities(
            pairs, fee_bps={"polymarket": 0, "kalshi": 200}
        )
        without = detect_opportunities(pairs)
        assert without[0]["profit_pct"] > (
            with_fees[0]["profit_pct"] if with_fees else 0
        )

    def test_below_min_profit_filtered(self):
        pairs = self._pair(
            {"yes_bid": 0.5505, "yes_ask": 0.56},
            {"yes_bid": 0.54, "yes_ask": 0.55},
        )
        assert detect_opportunities(pairs, min_profit_pct=5.0) == []

    def test_illiquid_markets_skipped(self):
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62, "liquidity": 50.0},
            {"yes_bid": 0.53, "yes_ask": 0.55},
        )
        assert detect_opportunities(pairs, min_liquidity_usd=100.0) == []

    def test_non_active_markets_skipped(self):
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62, "status": "closed"},
            {"yes_bid": 0.53, "yes_ask": 0.55},
        )
        assert detect_opportunities(pairs) == []

    def test_quality_scores_and_actionability(self):
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62, "liquidity": 20000.0},
            {"yes_bid": 0.53, "yes_ask": 0.55, "liquidity": 20000.0},
        )
        opp = detect_opportunities(pairs)[0]
        assert opp["liquidity_score"] == 1.0  # min liq >= 10k
        assert opp["spread_quality"] == 0.8  # avg spread 0.02
        assert opp["max_size_usd"] == pytest.approx(10000.0)  # min(liq)/2
        assert opp["is_actionable"] is True
        assert opp["annualized_return_pct"] == pytest.approx(
            opp["profit_pct"] * 365 / 30.0
        )
        assert opp["risk_adjusted_score"] == pytest.approx(
            opp["profit_pct"] * 0.5 + 1.0 * 100 * 0.3 + 0.8 * 100 * 0.2
        )

    def test_low_similarity_not_actionable(self):
        pairs = self._pair(
            {"yes_bid": 0.60, "yes_ask": 0.62},
            {"yes_bid": 0.53, "yes_ask": 0.55},
            similarity=0.72,
        )
        opp = detect_opportunities(pairs)[0]
        assert opp["is_actionable"] is False


class TestRunArbitrageScan:
    @pytest.fixture(autouse=True)
    def mem_cache(self, monkeypatch):
        conn = duckdb.connect(":memory:")
        monkeypatch.setattr("app.lib.market_cache._connection", conn)
        from app.lib import market_cache

        market_cache._init_tables(conn)
        yield conn

    def _env(self, markets, error=None):
        meta = {"symbol": "x", "source": "s", "ttl_seconds": 300, "is_stale": False}
        if error:
            meta["error"] = error
        return {"data": markets, "meta": meta}

    def test_scan_detects_and_persists(self, mem_cache):
        pm = [_market(yes_bid=0.60, yes_ask=0.62)]
        kx = [_market(platform="kalshi", market_id="KX-1", yes_bid=0.53, yes_ask=0.55)]

        def fake_get_markets(platform=None, **kw):
            return self._env(pm if platform == "polymarket" else kx)

        with patch(
            "app.lib.prediction_arbitrage.prediction_markets.get_markets",
            side_effect=fake_get_markets,
        ):
            result = run_arbitrage_scan()

        assert len(result["opportunities"]) == 1
        rows = mem_cache.execute(
            "SELECT buy_platform, profit_pct, is_actionable FROM arbitrage_opportunities"
        ).fetchall()
        assert rows[0][0] == "kalshi"

        from app.lib import market_cache

        latest = market_cache.get_latest_arbitrage_scan()
        assert len(latest) == 1
        assert latest[0]["buy_platform"] == "kalshi"

    def test_kalshi_unavailable_is_empty_scan_not_error(self):
        def fake_get_markets(platform=None, **kw):
            if platform == "kalshi":
                return self._env(None, error="Kalshi credentials not configured")
            return self._env([_market()])

        with patch(
            "app.lib.prediction_arbitrage.prediction_markets.get_markets",
            side_effect=fake_get_markets,
        ):
            result = run_arbitrage_scan()

        assert result["opportunities"] == []
        assert "kalshi" in result["message"].lower()


class TestScanTool:
    @pytest.mark.asyncio
    async def test_registered_read_with_render_hint(self):
        from app.lib.agent.builtin_tools import RENDER_HINTS, build_builtin_registry
        from app.lib.agent.tool_protocol import ToolClassification

        reg = build_builtin_registry()
        tool = reg.get("scan_prediction_arbitrage")
        assert tool is not None
        assert tool.classification == ToolClassification.READ
        assert RENDER_HINTS["scan_prediction_arbitrage"] == "table"

    @pytest.mark.asyncio
    async def test_handler_passes_params_and_returns_scan(self):
        from unittest.mock import MagicMock

        from app.lib.agent.builtin_tools import handle_scan_prediction_arbitrage
        from app.lib.agent.tool_protocol import ToolContext

        ctx = ToolContext(db=MagicMock(), user_id=1, conversation_id=1)
        scan = {"opportunities": [], "scanned": {}, "message": "m"}
        with patch(
            "app.lib.prediction_arbitrage.run_arbitrage_scan", return_value=scan
        ) as mock_scan:
            result = await handle_scan_prediction_arbitrage({"min_profit_pct": 2.0}, ctx)
        assert result.output == scan
        assert mock_scan.call_args.kwargs["min_profit_pct"] == 2.0

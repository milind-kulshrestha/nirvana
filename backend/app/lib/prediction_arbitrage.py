"""Cross-platform prediction-market matching + arbitrage detection.

Math ported from the standalone bot's ``analytics/event_matcher.py`` and
``analytics/arbitrage.py``; operates on the normalized market dicts emitted by
`app.lib.prediction_markets` (prices 0-1, liquidity USD).

Matching is heuristic (difflib title similarity 70% + category synonyms 20% +
close-date proximity 10%, greedy best-match at threshold 0.7) — false positives
are the product risk, so ``match_similarity`` rides on every opportunity row
and ``is_actionable`` gates on >= 0.8.

``run_arbitrage_scan`` is the single core: the agent tool calls it on demand
and the scheduler job (#142) calls it hourly. Results persist to the DuckDB
``arbitrage_opportunities`` table for the frontend and alert evaluation.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from difflib import SequenceMatcher

from app.lib import market_cache, prediction_markets

logger = logging.getLogger(__name__)

MATCH_THRESHOLD = 0.7

# Neither platform charges maker/taker fees on these paths today; keep the
# knob because Kalshi fee schedules vary by market.
DEFAULT_FEE_BPS = {"polymarket": 0.0, "kalshi": 0.0}

_CATEGORY_GROUPS = [
    {"politics", "political", "elections", "government"},
    {"sports", "sport", "athletics"},
    {"crypto", "cryptocurrency", "bitcoin", "ethereum"},
    {"finance", "financial", "economics", "economy", "markets"},
    {"entertainment", "celebrities", "media"},
    {"science", "technology", "tech"},
    {"weather", "climate"},
]


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    normalized = text.lower().strip()
    for prefix in ("will ", "will the ", "the "):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
    return normalized


def _categories_related(cat1: str, cat2: str) -> bool:
    return any(cat1 in group and cat2 in group for group in _CATEGORY_GROUPS)


def _similarity(a: dict, b: dict) -> float:
    """Similarity score: title 70% + category 20% + close-date proximity 10%."""
    title_score = (
        SequenceMatcher(
            None, _normalize_text(a.get("question")), _normalize_text(b.get("question"))
        ).ratio()
        * 0.7
    )

    category_score = 0.0
    if a.get("category") and b.get("category"):
        cat_a, cat_b = _normalize_text(a["category"]), _normalize_text(b["category"])
        if cat_a == cat_b:
            category_score = 0.2
        elif _categories_related(cat_a, cat_b):
            category_score = 0.1

    date_score = 0.0
    days_a, days_b = a.get("days_until_close"), b.get("days_until_close")
    if days_a is not None and days_b is not None:
        diff = abs(days_a - days_b)
        if diff <= 30:
            date_score = 0.1
        elif diff <= 90:
            date_score = 0.1 * (1 - (diff - 30) / 60)

    return title_score + category_score + date_score


def match_markets(
    source: list[dict], target: list[dict], threshold: float = MATCH_THRESHOLD
) -> list[tuple[dict, dict, float]]:
    """Greedy best-match pairs across platforms, sorted by similarity desc."""
    matches: list[tuple[dict, dict, float]] = []
    used_targets: set[int] = set()

    for src in source:
        best: tuple[dict, int] | None = None
        best_score = 0.0
        for i, tgt in enumerate(target):
            if i in used_targets:
                continue
            score = _similarity(src, tgt)
            if score > best_score and score >= threshold:
                best_score = score
                best = (tgt, i)
        if best:
            matches.append((src, best[0], best_score))
            used_targets.add(best[1])

    matches.sort(key=lambda m: m[2], reverse=True)
    return matches


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


def _liquidity_score(min_liq: float) -> float:
    if min_liq >= 10000:
        return 1.0
    if min_liq >= 5000:
        return 0.8
    if min_liq >= 1000:
        return 0.6
    if min_liq >= 100:
        return 0.4
    return 0.2


def _spread_quality(avg_spread: float) -> float:
    if avg_spread <= 0.01:
        return 1.0
    if avg_spread <= 0.02:
        return 0.8
    if avg_spread <= 0.05:
        return 0.6
    if avg_spread <= 0.10:
        return 0.4
    return 0.2


def detect_opportunities(
    matched_pairs: list[tuple[dict, dict, float]],
    min_profit_pct: float = 0.5,
    min_liquidity_usd: float = 100.0,
    fee_bps: dict[str, float] | None = None,
) -> list[dict]:
    """Both-direction arbitrage check on matched pairs; sorted by profit desc."""
    fee_bps = fee_bps if fee_bps is not None else DEFAULT_FEE_BPS
    opportunities: list[dict] = []

    for market_a, market_b, similarity in matched_pairs:
        if market_a.get("status") != "active" or market_b.get("status") != "active":
            continue
        if (market_a.get("liquidity") or 0) < min_liquidity_usd:
            continue
        if (market_b.get("liquidity") or 0) < min_liquidity_usd:
            continue
        if not all(
            m.get(k) is not None
            for m in (market_a, market_b)
            for k in ("yes_bid", "yes_ask")
        ):
            continue

        fee_a = 1 + fee_bps.get(market_a["platform"], 0.0) / 10000
        fee_b = 1 + fee_bps.get(market_b["platform"], 0.0) / 10000

        # Direction 1: buy A at ask (pay fees), sell B at bid (fees off revenue).
        cost_1 = market_a["yes_ask"] * fee_a
        profit_1 = market_b["yes_bid"] / fee_b - cost_1
        # Direction 2: the reverse.
        cost_2 = market_b["yes_ask"] * fee_b
        profit_2 = market_a["yes_bid"] / fee_a - cost_2

        profit_pct_1 = (profit_1 / cost_1) * 100 if cost_1 > 0 else 0
        profit_pct_2 = (profit_2 / cost_2) * 100 if cost_2 > 0 else 0

        if profit_pct_1 > profit_pct_2 and profit_pct_1 > 0:
            buy, sell = market_a, market_b
            profit_pct, profit_per_contract = profit_pct_1, profit_1
        elif profit_pct_2 > 0:
            buy, sell = market_b, market_a
            profit_pct, profit_per_contract = profit_pct_2, profit_2
        else:
            continue

        if profit_pct < min_profit_pct:
            continue

        min_liq = min(buy.get("liquidity") or 0, sell.get("liquidity") or 0)
        liquidity_score = _liquidity_score(min_liq)
        avg_spread = (
            (buy.get("yes_spread") or 1.0) + (sell.get("yes_spread") or 1.0)
        ) / 2
        spread_quality = _spread_quality(avg_spread)
        max_size_usd = min_liq / 2
        days_to_expiry = buy.get("days_until_close")

        opportunities.append(
            {
                "detected_at": datetime.now(timezone.utc).isoformat(),
                "buy_platform": buy["platform"],
                "sell_platform": sell["platform"],
                "buy_market_id": buy["market_id"],
                "sell_market_id": sell["market_id"],
                "buy_question": buy.get("question"),
                "sell_question": sell.get("question"),
                "buy_price": buy["yes_ask"],
                "sell_price": sell["yes_bid"],
                "profit_pct": profit_pct,
                "profit_per_contract": profit_per_contract,
                "max_size_usd": max_size_usd,
                "liquidity_score": liquidity_score,
                "spread_quality": spread_quality,
                "match_similarity": similarity,
                "time_to_expiry_days": days_to_expiry,
                "annualized_return_pct": (
                    profit_pct * 365.0 / days_to_expiry
                    if days_to_expiry and days_to_expiry > 0
                    else None
                ),
                "risk_adjusted_score": (
                    profit_pct * 0.5
                    + liquidity_score * 100 * 0.3
                    + spread_quality * 100 * 0.2
                ),
                "is_actionable": (
                    profit_pct >= 1.0
                    and liquidity_score >= 0.5
                    and max_size_usd >= 10.0
                    and similarity >= 0.8
                ),
            }
        )

    opportunities.sort(key=lambda o: o["profit_pct"], reverse=True)
    return opportunities


# ---------------------------------------------------------------------------
# Scan (tool + scheduler entry point)
# ---------------------------------------------------------------------------


def run_arbitrage_scan(
    min_profit_pct: float = 0.5,
    min_liquidity_usd: float = 100.0,
    limit_per_platform: int = 250,
) -> dict:
    """Fetch both platforms, match, detect, persist, and return the scan.

    Kalshi being unconfigured degrades to an empty scan with a clear message
    (Polymarket alone has nothing to arbitrage against), never an exception.
    """
    per_platform: dict[str, list[dict]] = {}
    errors: list[str] = []
    for platform in prediction_markets.PLATFORMS:
        env = prediction_markets.get_markets(
            platform=platform, status="active", limit=limit_per_platform
        )
        if env["data"] is None:
            errors.append(f"{platform}: {env['meta'].get('error', 'unavailable')}")
            per_platform[platform] = []
        else:
            per_platform[platform] = env["data"]

    poly, kalshi = per_platform["polymarket"], per_platform["kalshi"]
    scanned = {p: len(m) for p, m in per_platform.items()}

    if not poly or not kalshi:
        message = "Cross-platform arbitrage needs both platforms; " + "; ".join(
            errors or ["one platform returned no active markets"]
        )
        logger.info("arbitrage_scan skipped: %s", message)
        return {"opportunities": [], "scanned": scanned, "message": message}

    pairs = match_markets(poly, kalshi)
    opportunities = detect_opportunities(
        pairs, min_profit_pct=min_profit_pct, min_liquidity_usd=min_liquidity_usd
    )

    try:
        market_cache.record_arbitrage_scan(opportunities)
    except Exception:
        logger.debug("Failed to persist arbitrage scan", exc_info=True)

    return {
        "opportunities": opportunities,
        "scanned": scanned,
        "matched_pairs": len(pairs),
        "message": (
            f"Scanned {scanned['polymarket']} Polymarket + {scanned['kalshi']} Kalshi "
            f"markets; {len(pairs)} matched pairs; {len(opportunities)} opportunities."
        ),
    }


def run_scheduled_refresh(limit_per_platform: int = 100) -> None:
    """Hourly scheduler body: snapshot active markets, then scan for arbitrage.

    Snapshots feed the ``prediction_market_snapshots`` time series (queryable
    via the agent's query_market_data tool); the scan persists for the
    frontend and the ``arbitrage_opportunity`` alert evaluator. Owns its own
    error handling; the scheduler shim wraps import failures only.
    """
    try:
        env = prediction_markets.get_markets(limit=limit_per_platform)
        for market in env["data"] or []:
            try:
                market_cache.append_prediction_snapshot(market)
            except Exception:
                logger.debug(
                    "Snapshot append failed for %s",
                    market.get("market_id"),
                    exc_info=True,
                )
        result = run_arbitrage_scan(limit_per_platform=limit_per_platform)
        logger.info("prediction refresh: %s", result["message"])

        # Prediction alerts evaluate here, 24/7 — the market-hours
        # evaluate_alerts_job would leave them blind nights and weekends.
        from app.lib.alerts import evaluation

        evaluation.run_alert_evaluation(only_prediction=True)
    except Exception:
        logger.exception("run_scheduled_refresh failed")

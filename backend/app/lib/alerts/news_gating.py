"""Server-side gating for ``news_breaking`` alerts (issue #185).

Port of worldmonitor's ``breaking-news-alerts.ts`` noise controls, run
server-side inside the alert eval job instead of in the browser. Per armed
alert, headlines linked to its symbol (#183) are filtered by recency on
``published_at`` (undated never counts), source tier (tier >= 3 dropped),
dedupe (``guid_hash`` already fired for this alert) and a per-user global
cooldown; survivors are scored 0-100 and the best one (max importance, tie
newest) becomes ``snapshot["breaking"]``.

Importance comes from OpenRouter Jev (a non-LLM decision model, Decisions API
Score question). No key / error / timeout / low confidence falls back to a
deterministic tier + keyword rule. State lives in-DB: fired hashes in
``Alert.params["_fired"]``, cooldowns from ``Alert.last_triggered_at``.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import httpx

from app.lib.briefing.feeds import fetch_all_feeds, load_feeds_config

logger = logging.getLogger(__name__)

DEFAULTS: dict = {
    "recency_minutes": 60,
    "global_cooldown_minutes": 15,
    "fired_cap": 200,
    "max_tier": 2,  # tier >= 3 (aggregator / low-trust) never counts as breaking
    "min_importance": 40,
    "sensitivity": "critical-and-high",
    "sensitivity_floors": {"critical": 70, "critical-and-high": 50},
    # Fallback scorer: tier base + per-keyword bonus, capped at 100.
    "tier_base": {1: 40, 2: 25},
    "keyword_bonus": 15,
    "keywords": frozenset(
        {
            "breaking",
            "halt",
            "halts",
            "halted",
            "bankruptcy",
            "lawsuit",
            "fraud",
            "investigation",
            "probe",
            "recall",
            "recalls",
            "resigns",
            "sec",
            "downgrade",
            "downgrades",
            "merger",
            "acquisition",
            "acquire",
            "guidance",
            "default",
            "layoffs",
        }
    ),
    "jev_url": "https://openrouter.ai/api/alpha/decisions",
    "jev_model": "typesafe/jev-1.13",
    "jev_timeout": 5,
    "jev_min_confidence": 0.5,
    # Ordered Score levels minor|notable|major|critical -> 0/33/67/100.
    "jev_criteria": [
        "minor: routine, no material impact on the stock",
        "notable: worth knowing, modest likely impact",
        "major: material news likely to move the stock",
        "critical: urgent, potentially thesis-changing news",
    ],
    "jev_levels": [0, 33, 67, 100],
}


def _naive_utc(dt: datetime) -> datetime:
    """DB datetimes are naive UTC; bring an aware clock onto the same footing."""
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


# --- importance ----------------------------------------------------------------


def fallback_score(title: str, tier: int) -> int:
    """Deterministic importance: tier base + keyword hits, capped at 100."""
    words = set(re.findall(r"[a-z]+", title.lower()))
    hits = len(words & DEFAULTS["keywords"])
    base = DEFAULTS["tier_base"].get(tier, 0)
    return min(100, base + hits * DEFAULTS["keyword_bonus"])


def jev_score(title: str, symbol: str, *, api_key: str, post=httpx.post) -> int | None:
    """Jev Score for a headline, 0-100; None when unavailable or unsure."""
    if not api_key:
        return None
    try:
        resp = post(
            DEFAULTS["jev_url"],
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": DEFAULTS["jev_model"],
                "state": {"symbol": symbol, "headline": title},
                "questions": {
                    "importance": {
                        "type": "score",
                        "instructions": (
                            f"What does this headline say about {symbol}? "
                            f"How important is it for a holder of {symbol}?"
                        ),
                        "criteria": DEFAULTS["jev_criteria"],
                    }
                },
            },
            timeout=DEFAULTS["jev_timeout"],
        )
        resp.raise_for_status()
        answer = resp.json()["answers"]["importance"]
        if float(answer["confidence"]) < DEFAULTS["jev_min_confidence"]:
            return None
        levels = DEFAULTS["jev_levels"]
        weighted = sum(
            float(p) * levels[int(i)] for i, p in answer["probabilities"].items()
        )
        return max(0, min(100, round(weighted)))
    except Exception:
        logger.warning("news_gating: Jev scoring failed for %s", symbol, exc_info=True)
        return None


def _api_key() -> str:
    from app.config import settings

    return settings.OPENROUTER_API_KEY


# ponytail: unbounded-lifetime cache keyed by headline; restart clears it.
@lru_cache(maxsize=4096)
def _cached_importance(guid_hash: str, title: str, tier: int, symbol: str) -> int:
    score = jev_score(title, symbol, api_key=_api_key())
    if score is not None:
        logger.info("news_gating: scorer=jev %s %s -> %d", symbol, guid_hash[:8], score)
        return score
    score = fallback_score(title, tier)
    logger.info(
        "news_gating: scorer=fallback %s %s -> %d", symbol, guid_hash[:8], score
    )
    return score


def default_importance(item, symbol: str) -> int:
    """Importance 0-100 for a staged ``NewsItem``; scored once per headline."""
    return _cached_importance(item.guid_hash, item.title, item.source_tier, symbol)


# --- feed refresh --------------------------------------------------------------


def refresh_breaking_news(db, user_ids) -> None:
    """Fetch + stage feeds, then link the batch to each user's holdings.

    Failures are logged and swallowed: no fresh news means no candidate, never
    a trip and never a crashed eval job.
    """
    from app.lib.briefing.feeds import stage_news_items
    from app.lib.briefing.news_match import link_news_items
    from app.models.briefing import NewsItem

    try:
        items = fetch_all_feeds(load_feeds_config())
        stage_news_items(db, items)
        rows = (
            db.query(NewsItem)
            .filter(NewsItem.guid_hash.in_([i.guid_hash for i in items]))
            .all()
            if items
            else []
        )
        for user_id in user_ids:
            link_news_items(db, rows, user_id)
    except Exception:
        db.rollback()
        logger.warning("news_gating: breaking-news refresh failed", exc_info=True)


# --- gating --------------------------------------------------------------------


def _in_global_cooldown(db, user_id: int, now: datetime) -> bool:
    from app.models.alert import Alert

    cutoff = now - timedelta(minutes=DEFAULTS["global_cooldown_minutes"])
    fired = (
        db.query(Alert.last_triggered_at)
        .filter(
            Alert.user_id == user_id,
            Alert.condition_type == "news_breaking",
            Alert.last_triggered_at.isnot(None),
        )
        .all()
    )
    return any(_naive_utc(row[0]) >= cutoff for row in fired)


def breaking_snapshot(db, alert, now: datetime, *, importance_fn=None) -> dict:
    """Snapshot for one ``news_breaking`` alert: the best gated candidate or None.

    Returns ``{"breaking": <schema E candidate> | None, "guid_hash": str | None}``.
    """
    from app.models.briefing import NewsItem, NewsSymbolLink

    empty = {"breaking": None, "guid_hash": None}
    now = _naive_utc(now)
    if _in_global_cooldown(db, alert.user_id, now):
        return empty

    fired = set((alert.params or {}).get("_fired", []))
    rows = (
        db.query(NewsItem)
        .join(NewsSymbolLink, NewsSymbolLink.news_item_id == NewsItem.id)
        .filter(
            NewsSymbolLink.symbol == alert.symbol.upper(),
            NewsItem.published_missing.is_(False),
            NewsItem.published_at.isnot(None),
            NewsItem.published_at
            >= now - timedelta(minutes=DEFAULTS["recency_minutes"]),
            NewsItem.published_at <= now,
            NewsItem.source_tier <= DEFAULTS["max_tier"],
        )
        .all()
    )
    rows = [r for r in rows if r.guid_hash not in fired]
    if not rows:
        return empty

    score = importance_fn or default_importance
    scored = [(score(r, alert.symbol.upper()), r.published_at, r) for r in rows]
    importance, _, best = max(scored, key=lambda s: (s[0], s[1]))
    return {
        "breaking": {
            "headline": best.title,
            "source": best.feed_name,
            "tier": best.source_tier,
            "importance": int(importance),
            "link": best.link,
            "published_at": best.published_at.isoformat(),
        },
        "guid_hash": best.guid_hash,
    }


def record_fired(alert, guid_hash: str) -> None:
    """Remember a fired headline on the alert (capped), so it never re-fires."""
    params = dict(alert.params or {})
    fired = [h for h in params.get("_fired", []) if h != guid_hash] + [guid_hash]
    params["_fired"] = fired[-DEFAULTS["fired_cap"] :]
    alert.params = params  # reassign: JSON columns don't track in-place mutation

"""Market Radar REST API (issue #186) — one snapshot for the /radar page.

Aggregates the regime composite (#181), news on holdings (#183), signal
convergence (#184) and curated index/commodity quotes. Each leg runs in its
own try: a failed leg comes back as null/[] with ``errors[leg]`` set, never a
500. Quotes are consumed as envelopes from ``market_data`` (never re-wrapped).
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib import market_data, market_internals
from app.lib.briefing.convergence import convergence
from app.lib.briefing.news_match import holdings_universe
from app.models.briefing import NewsItem, NewsSymbolLink
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

TILE_SYMBOLS = ["^GSPC", "^IXIC", "^VIX", "^TNX", "CL=F", "GC=F", "BTC-USD"]
NEWS_LOOKBACK_HOURS = 36
NEWS_LIMIT = 20
CONVERGENCE_LIMIT = 10


def _tile(symbol: str) -> dict:
    env = market_data.get_quote(symbol)
    meta = env.get("meta") or {}
    data = env.get("data")
    if meta.get("error") or not isinstance(data, dict):
        return {"symbol": symbol, "error": meta.get("error") or "no data"}
    # ^TNX passes through as yield percent — the same value market_internals uses.
    return {
        "symbol": symbol,
        "price": data.get("price"),
        "change_percent": data.get("change_percent"),
        "stale": bool(meta.get("is_stale")),
    }


def _holdings_news(db: Session, user_id: int) -> list[dict]:
    symbols = holdings_universe(db, user_id)
    if not symbols:
        return []
    ts = func.coalesce(NewsItem.published_at, NewsItem.fetched_at)
    cutoff = datetime.utcnow() - timedelta(hours=NEWS_LOOKBACK_HOURS)
    linked = db.query(NewsSymbolLink.news_item_id).filter(
        NewsSymbolLink.symbol.in_(symbols)
    )
    items = (
        db.query(NewsItem)
        .filter(NewsItem.id.in_(linked), ts >= cutoff)
        .order_by(ts.desc())
        .limit(NEWS_LIMIT)
        .all()
    )
    links: dict[int, list[str]] = {}
    for item_id, sym in db.query(
        NewsSymbolLink.news_item_id, NewsSymbolLink.symbol
    ).filter(
        NewsSymbolLink.news_item_id.in_([i.id for i in items]),
        NewsSymbolLink.symbol.in_(symbols),
    ):
        links.setdefault(item_id, []).append(sym)
    return [
        {
            "id": i.id,
            "title": i.title,
            "link": i.link,
            "source": i.feed_name,
            "tier": i.source_tier,
            "symbols": sorted(links.get(i.id, [])),
            # Stored naive UTC; mark it so the page renders local time.
            "published_at": (i.published_at or i.fetched_at).isoformat() + "Z",
        }
        for i in items
    ]


@router.get("/snapshot")
def get_snapshot(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Regime + tiles + holdings news + convergence; failed legs degrade."""
    legs = {
        "regime": (lambda: market_internals.regime_for_user(db, current_user.id), None),
        "tiles": (lambda: [_tile(s) for s in TILE_SYMBOLS], []),
        "holdings_news": (lambda: _holdings_news(db, current_user.id), []),
        "convergence": (
            lambda: convergence(db, current_user.id)[:CONVERGENCE_LIMIT],
            [],
        ),
    }
    body: dict = {"as_of": datetime.now(timezone.utc).isoformat(), "errors": {}}
    for name, (fetch, empty) in legs.items():
        try:
            body[name] = fetch()
        except Exception as exc:
            logger.warning("radar: %s leg failed", name, exc_info=True)
            db.rollback()  # a failed query must not poison later legs (Postgres)
            body[name] = empty
            body["errors"][name] = str(exc)
    return body

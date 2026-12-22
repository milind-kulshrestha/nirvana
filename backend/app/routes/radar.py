"""Market Radar REST API (issue #186) — one snapshot for the /radar page.

Aggregates the regime composite (#181), news on holdings (#183), signal
convergence (#184), recent individual signals, curated index/commodity quotes
(with 30d sparklines), and SPDR sector ETF heatmap quotes. Each leg runs in
its own try: a failed leg comes back as null/[] with ``errors[leg]`` set,
never a 500. Market-data legs fetch concurrently and snapshots are cached
short-term per user (bypassed via ``?refresh=true``).
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib import market_data, market_internals
from app.lib.briefing import feeds as briefing_feeds
from app.lib.briefing.convergence import REGIME_SUBJECT, convergence
from app.lib.briefing.news_match import holdings_universe
from app.models.briefing import NewsItem, NewsSymbolLink, Signal
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

TILE_SYMBOLS = ["^GSPC", "^IXIC", "^VIX", "^TNX", "CL=F", "GC=F", "BTC-USD"]
SECTOR_ETFS: list[tuple[str, str]] = [
    ("XLK", "Technology"),
    ("XLF", "Financials"),
    ("XLV", "Health Care"),
    ("XLY", "Cons. Disc."),
    ("XLC", "Comm. Svcs"),
    ("XLI", "Industrials"),
    ("XLP", "Cons. Staples"),
    ("XLE", "Energy"),
    ("XLU", "Utilities"),
    ("XLRE", "Real Estate"),
    ("XLB", "Materials"),
]
SPARKLINE_DAYS = 30
SPARKLINE_POINTS = 20
NEWS_LOOKBACK_HOURS = 36
NEWS_LIMIT = 20
CONVERGENCE_LIMIT = 10
RECENT_SIGNALS_DAYS = 14
RECENT_SIGNALS_LIMIT = 8

_SNAPSHOT_TTL_SECONDS = 180.0
_SNAPSHOT_CACHE: dict[int, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def clear_cache() -> None:
    """Clear in-memory radar snapshot cache (used by tests and manual refresh)."""
    with _CACHE_LOCK:
        _SNAPSHOT_CACHE.clear()


def _sparkline(symbol: str) -> list[float]:
    """Return normalized [0..1] recent closes for a macro tile, or [] on miss."""
    try:
        env = market_data.get_ohlcv(symbol, days=SPARKLINE_DAYS)
    except Exception:
        return []
    meta = env.get("meta") or {}
    rows = env.get("data")
    if meta.get("error") or not isinstance(rows, list):
        return []
    closes: list[float] = []
    for r in rows[-SPARKLINE_POINTS:]:
        if isinstance(r, dict) and r.get("close") is not None:
            try:
                closes.append(float(r["close"]))
            except (TypeError, ValueError):
                continue
    if len(closes) < 2:
        return []
    lo = min(closes)
    hi = max(closes)
    span = hi - lo
    if span == 0:
        return [0.5] * len(closes)
    return [round((c - lo) / span, 4) for c in closes]


def _tile(symbol: str) -> dict:
    env = market_data.get_quote(symbol)
    meta = env.get("meta") or {}
    data = env.get("data")
    if meta.get("error") or not isinstance(data, dict):
        return {"symbol": symbol, "error": meta.get("error") or "no data"}
    # ^TNX passes through as yield percent — the same value market_internals uses.
    tile = {
        "symbol": symbol,
        "price": data.get("price"),
        "change_percent": data.get("change_percent"),
        "stale": bool(meta.get("is_stale")),
    }
    spark = _sparkline(symbol)
    if spark:
        tile["sparkline"] = spark
    return tile


def _sector(symbol: str, name: str) -> dict:
    env = market_data.get_quote(symbol)
    meta = env.get("meta") or {}
    data = env.get("data")
    if meta.get("error") or not isinstance(data, dict):
        return {
            "symbol": symbol,
            "name": name,
            "error": meta.get("error") or "no data",
        }
    return {
        "symbol": symbol,
        "name": name,
        "price": data.get("price"),
        "change_percent": data.get("change_percent"),
        "stale": bool(meta.get("is_stale")),
    }


def _fetch_tiles() -> list[dict]:
    with ThreadPoolExecutor(max_workers=min(8, len(TILE_SYMBOLS))) as pool:
        return list(pool.map(_tile, TILE_SYMBOLS))


def _fetch_sectors() -> list[dict]:
    with ThreadPoolExecutor(max_workers=min(8, len(SECTOR_ETFS))) as pool:
        return list(pool.map(lambda pair: _sector(pair[0], pair[1]), SECTOR_ETFS))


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


def _news_last_fetched(db: Session) -> str | None:
    latest = db.query(func.max(NewsItem.fetched_at)).scalar()
    if latest is None:
        return None
    return latest.isoformat() + "Z"


def _recent_signals(db: Session, user_id: int) -> list[dict]:
    """Recent individual scored signals (14d), used as fallback when no subject has 2+."""
    cutoff = date.today() - timedelta(days=RECENT_SIGNALS_DAYS)
    rows = (
        db.query(Signal)
        .filter(
            Signal.user_id == user_id,
            Signal.run_date >= cutoff,
            Signal.subject != REGIME_SUBJECT,
        )
        .order_by(Signal.run_date.desc(), Signal.score.desc(), Signal.id.desc())
        .limit(RECENT_SIGNALS_LIMIT)
        .all()
    )
    return [
        {
            "id": s.id,
            "subject": s.subject,
            "subject_type": s.subject_type,
            "signal_type": s.signal_type,
            "score": s.score,
            "why_now": s.why_now,
            "run_date": s.run_date.isoformat(),
        }
        for s in rows
    ]


@router.get("/snapshot")
def get_snapshot(
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Regime + tiles + sectors + holdings news + convergence; failed legs degrade."""
    now_mono = time.monotonic()
    if not refresh:
        with _CACHE_LOCK:
            cached = _SNAPSHOT_CACHE.get(current_user.id)
            if cached and (now_mono - cached[0]) < _SNAPSHOT_TTL_SECONDS:
                return cached[1]
    else:
        try:
            briefing_feeds.refresh_news_feeds(db, current_user.id)
        except Exception:
            db.rollback()
            logger.warning("radar: live news refresh failed", exc_info=True)

    body: dict = {"as_of": datetime.now(timezone.utc).isoformat(), "errors": {}}

    # Kick off pure market-data legs concurrently while DB-bound legs run on the request thread.
    with ThreadPoolExecutor(max_workers=2) as pool:
        tiles_fut = pool.submit(_fetch_tiles)
        sectors_fut = pool.submit(_fetch_sectors)

        db_legs = {
            "regime": (
                lambda: market_internals.regime_for_user(db, current_user.id),
                None,
            ),
            "holdings_news": (lambda: _holdings_news(db, current_user.id), []),
            "convergence": (
                lambda: convergence(db, current_user.id)[:CONVERGENCE_LIMIT],
                [],
            ),
            "recent_signals": (lambda: _recent_signals(db, current_user.id), []),
            "news_last_fetched": (lambda: _news_last_fetched(db), None),
        }
        for name, (fetch, empty) in db_legs.items():
            try:
                body[name] = fetch()
            except Exception as exc:
                logger.warning("radar: %s leg failed", name, exc_info=True)
                db.rollback()  # a failed query must not poison later legs (Postgres)
                body[name] = empty
                body["errors"][name] = str(exc)

        for name, fut in (("tiles", tiles_fut), ("sectors", sectors_fut)):
            try:
                body[name] = fut.result()
            except Exception as exc:
                logger.warning("radar: %s leg failed", name, exc_info=True)
                body[name] = []
                body["errors"][name] = str(exc)

    if not body["errors"]:
        with _CACHE_LOCK:
            _SNAPSHOT_CACHE[current_user.id] = (time.monotonic(), body)

    return body

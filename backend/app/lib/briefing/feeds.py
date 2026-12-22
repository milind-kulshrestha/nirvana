"""RSS/Atom feed fetch, parse, and staging for the daily briefing (issue #98).

Feeds are fetched and staged into ``news_items`` *before* the agent turn runs:
dedupe happens before the LLM sees anything, network flakiness lives outside
the LLM loop, and the agent turn becomes a pure function of staged rows.

No feedparser dependency — httpx (already a dep) + stdlib ``xml.etree``.
"""

from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

import httpx

logger = logging.getLogger(__name__)

CONFIG_PATH = Path.home() / ".nirvana" / "briefing" / "feeds.json"

# Source tiers (reference: worldmonitor's Tier 1-4 model): 1 = wire/primary,
# 2 = major outlet, 3 = default/aggregator, 4 = low-trust. ``type`` is
# "native" (publisher RSS) or "google_news" (Google News RSS search proxy).
# ``tier``/``type`` are optional in a user feeds.json; see ``source_tier_for``.
DEFAULT_TIER = 3

_GN = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="

DEFAULT_FEEDS_CONFIG: dict = {
    "feeds": [
        {
            "name": "Reuters Business",
            "url": "https://feeds.reuters.com/reuters/businessNews",
            "category": "markets",
            "tier": 1,
            "type": "native",
        },
        {
            "name": "CNBC Top News",
            "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
            "category": "markets",
            "tier": 2,
            "type": "native",
        },
        {
            "name": "MarketWatch Top Stories",
            "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
            "category": "markets",
            "tier": 2,
            "type": "native",
        },
        {
            "name": "Federal Reserve Press Releases",
            "url": "https://www.federalreserve.gov/feeds/press_all.xml",
            "category": "macro",
            "tier": 1,
            "type": "native",
        },
        {
            "name": "Yahoo Finance",
            "url": "https://finance.yahoo.com/news/rssindex",
            "category": "markets",
            "tier": 3,
            "type": "native",
        },
        {
            "name": "ECB Press Releases",
            "url": "https://www.ecb.europa.eu/rss/press.html",
            "category": "macro",
            "tier": 1,
            "type": "native",
        },
        {
            "name": "Google News: Economy",
            "url": _GN + "inflation+OR+jobs+report+OR+GDP+economy+when:1d",
            "category": "macro",
            "tier": 3,
            "type": "google_news",
        },
        {
            "name": "OilPrice.com",
            "url": "https://oilprice.com/rss/main",
            "category": "commodities",
            "tier": 3,
            "type": "native",
        },
        {
            "name": "Google News: Commodities",
            "url": _GN + "oil+OR+gold+OR+copper+commodities+when:1d",
            "category": "commodities",
            "tier": 3,
            "type": "google_news",
        },
        {
            "name": "Google News: Rates",
            "url": _GN + "treasury+yields+OR+bond+market+when:1d",
            "category": "rates",
            "tier": 3,
            "type": "google_news",
        },
        {
            "name": "CoinDesk",
            "url": "https://www.coindesk.com/arc/outboundfeeds/rss/",
            "category": "crypto",
            "tier": 2,
            "type": "native",
        },
        {
            "name": "Cointelegraph",
            "url": "https://cointelegraph.com/rss",
            "category": "crypto",
            "tier": 3,
            "type": "native",
        },
    ],
    "lookback_hours": 36,
    "max_items_per_feed": 25,
}


def source_tier_for(feed: dict) -> int:
    """Configured tier (1-4) for a feed; ``DEFAULT_TIER`` when unset or invalid."""
    tier = feed.get("tier")
    return tier if tier in (1, 2, 3, 4) else DEFAULT_TIER


@dataclass
class FeedItem:
    """One parsed feed entry, ready to stage."""

    guid_hash: str
    feed_name: str
    feed_url: str
    title: str
    link: str
    summary: str | None
    published_at: datetime | None
    # Missing/unparseable pubDate: staged, but never counted as recent.
    published_missing: bool = False
    source_tier: int = DEFAULT_TIER


def load_feeds_config() -> dict:
    """Read ``~/.nirvana/briefing/feeds.json``; fall back to safe defaults."""
    try:
        config = json.loads(CONFIG_PATH.read_text())
    except FileNotFoundError:
        return DEFAULT_FEEDS_CONFIG
    except (OSError, json.JSONDecodeError):
        logger.warning("briefing: unreadable feeds.json, using defaults", exc_info=True)
        return DEFAULT_FEEDS_CONFIG
    if not isinstance(config, dict) or not config.get("feeds"):
        return DEFAULT_FEEDS_CONFIG
    return {**DEFAULT_FEEDS_CONFIG, **config}


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return parsedate_to_datetime(text)  # RFC 822 (RSS pubDate)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))  # ISO (Atom)
    except ValueError:
        return None


def _entry_to_item(fields: dict, feed_url: str, feed_name: str) -> FeedItem | None:
    title = (fields.get("title") or "").strip()
    link = (fields.get("link") or "").strip()
    if not title or not link:
        return None
    guid = fields.get("guid") or fields.get("id") or ""
    guid_hash = hashlib.sha256(f"{guid}∥{link}".encode()).hexdigest()
    published = _parse_date(fields.get("pubDate") or fields.get("updated"))
    if published and published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return FeedItem(
        guid_hash=guid_hash,
        feed_name=feed_name,
        feed_url=feed_url,
        title=title,
        link=link,
        summary=(fields.get("description") or fields.get("summary") or "").strip()
        or None,
        published_at=published,
        published_missing=published is None,
    )


def parse_feed(xml_text: str, feed_url: str, feed_name: str) -> list[FeedItem]:
    """Parse RSS 2.0 or Atom XML. Malformed input returns [] instead of raising."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        logger.warning("briefing: skipping malformed feed %s", feed_url)
        return []

    items: list[FeedItem] = []
    for entry in root.iter():
        if _strip_ns(entry.tag) not in ("item", "entry"):
            continue
        fields: dict = {}
        for child in entry:
            tag = _strip_ns(child.tag)
            if tag == "link" and not (child.text or "").strip():
                fields["link"] = child.get("href")  # Atom <link href=…/>
            else:
                fields[tag] = child.text
        item = _entry_to_item(fields, feed_url, feed_name)
        if item:
            items.append(item)
    return items


def fetch_all_feeds(
    config: dict, *, http_get=httpx.get, now: datetime | None = None
) -> list[FeedItem]:
    """Fetch and parse every configured feed in parallel. A failing feed is skipped.

    Dated items older than ``lookback_hours`` (compared in UTC) are dropped;
    undated items are kept with ``published_missing=True``.
    """
    max_items = config.get("max_items_per_feed", 25)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(hours=config.get("lookback_hours", 36))
    feeds = config.get("feeds", [])
    if not feeds:
        return []

    def _fetch_one(feed: dict) -> list[FeedItem]:
        try:
            resp = http_get(feed["url"], timeout=15, follow_redirects=True)
            resp.raise_for_status()
            parsed = parse_feed(resp.text, feed["url"], feed.get("name", feed["url"]))
        except Exception:
            logger.warning("briefing: feed fetch failed: %s", feed.get("url"))
            return []
        fresh = [i for i in parsed if i.published_at is None or i.published_at >= cutoff]
        tier = source_tier_for(feed)
        out: list[FeedItem] = []
        for item in fresh[:max_items]:
            item.source_tier = tier
            out.append(item)
        return out

    items: list[FeedItem] = []
    if len(feeds) == 1:
        items.extend(_fetch_one(feeds[0]))
    else:
        with ThreadPoolExecutor(max_workers=min(6, len(feeds))) as pool:
            for batch in pool.map(_fetch_one, feeds):
                items.extend(batch)
    return items


def refresh_news_feeds(db, user_id: int, *, fetch=None) -> int:
    """Fetch configured RSS feeds and stage + link new items for ``user_id``."""
    items = (fetch or (lambda: fetch_all_feeds(load_feeds_config())))()
    return stage_news_items(db, items, user_id=user_id)


def stage_news_items(db, items: list[FeedItem], user_id: int | None = None) -> int:
    """Insert items into ``news_items``, skipping known guid_hashes. Returns inserted count.

    With ``user_id``, newly staged items are linked to that user's holdings
    (issue #183). A linking failure never un-stages news.
    """
    from app.models.briefing import NewsItem

    if not items:
        return 0
    hashes = [i.guid_hash for i in items]
    existing = {
        row[0]
        for row in db.query(NewsItem.guid_hash)
        .filter(NewsItem.guid_hash.in_(hashes))
        .all()
    }
    new_rows = []
    for item in items:
        if item.guid_hash in existing:
            continue
        existing.add(item.guid_hash)  # dedupe within the batch too
        new_rows.append(
            NewsItem(
                guid_hash=item.guid_hash,
                feed_name=item.feed_name,
                feed_url=item.feed_url,
                title=item.title,
                link=item.link,
                summary=item.summary,
                published_at=item.published_at.astimezone(timezone.utc).replace(tzinfo=None)
                if item.published_at
                else None,
                published_missing=item.published_missing,
                source_tier=item.source_tier,
            )
        )
    db.add_all(new_rows)
    db.commit()
    if user_id is not None and new_rows:
        from app.lib.briefing.news_match import link_news_items

        try:
            link_news_items(db, new_rows, user_id)
        except Exception:
            db.rollback()
            logger.warning("briefing: news linking failed", exc_info=True)
    return len(new_rows)

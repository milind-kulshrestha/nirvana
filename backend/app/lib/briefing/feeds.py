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
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

import httpx

logger = logging.getLogger(__name__)

CONFIG_PATH = Path.home() / ".nirvana" / "briefing" / "feeds.json"

DEFAULT_FEEDS_CONFIG: dict = {
    "feeds": [
        {
            "name": "Reuters Business",
            "url": "https://feeds.reuters.com/reuters/businessNews",
            "category": "markets",
        },
        {
            "name": "CNBC Top News",
            "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
            "category": "markets",
        },
        {
            "name": "MarketWatch Top Stories",
            "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
            "category": "markets",
        },
        {
            "name": "Federal Reserve Press Releases",
            "url": "https://www.federalreserve.gov/feeds/press_all.xml",
            "category": "macro",
        },
        {
            "name": "Yahoo Finance",
            "url": "https://finance.yahoo.com/news/rssindex",
            "category": "markets",
        },
    ],
    "lookback_hours": 36,
    "max_items_per_feed": 25,
}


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


def fetch_all_feeds(config: dict, *, http_get=httpx.get) -> list[FeedItem]:
    """Fetch and parse every configured feed. A failing feed is skipped."""
    max_items = config.get("max_items_per_feed", 25)
    items: list[FeedItem] = []
    for feed in config.get("feeds", []):
        try:
            resp = http_get(feed["url"], timeout=15, follow_redirects=True)
            resp.raise_for_status()
            parsed = parse_feed(resp.text, feed["url"], feed.get("name", feed["url"]))
        except Exception:
            logger.warning("briefing: feed fetch failed: %s", feed.get("url"))
            continue
        items.extend(parsed[:max_items])
    return items


def stage_news_items(db, items: list[FeedItem]) -> int:
    """Insert items into ``news_items``, skipping known guid_hashes. Returns inserted count."""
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
    inserted = 0
    for item in items:
        if item.guid_hash in existing:
            continue
        existing.add(item.guid_hash)  # dedupe within the batch too
        db.add(
            NewsItem(
                guid_hash=item.guid_hash,
                feed_name=item.feed_name,
                feed_url=item.feed_url,
                title=item.title,
                link=item.link,
                summary=item.summary,
                published_at=item.published_at.replace(tzinfo=None)
                if item.published_at
                else None,
            )
        )
        inserted += 1
    db.commit()
    return inserted

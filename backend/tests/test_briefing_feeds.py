"""Tests for the briefing feed fetch/parse/stage layer (issue #98, Phase 1).

No network: fetch is driven through a stubbed ``http_get``. Covers RSS 2.0 and
Atom parsing, malformed-feed skip, guid dedupe on staging, and config defaults.
"""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.briefing.feeds import (
    DEFAULT_FEEDS_CONFIG,
    fetch_all_feeds,
    load_feeds_config,
    parse_feed,
    stage_news_items,
)
from app.models.briefing import NewsItem
from app.models.user import User

RSS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <title>Test Feed</title>
  <item>
    <title>NVDA guides Q3 revenue to $54B</title>
    <link>https://example.com/nvda</link>
    <guid>nvda-guid-1</guid>
    <description>Beats $52B consensus.</description>
    <pubDate>Mon, 06 Jul 2026 09:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Fed holds rates</title>
    <link>https://example.com/fed</link>
    <description>No guid on this one.</description>
  </item>
</channel></rss>
"""

ATOM_XML = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom Feed</title>
  <entry>
    <title>AAPL announces buyback</title>
    <link href="https://example.com/aapl"/>
    <id>aapl-entry-1</id>
    <summary>New $90B authorization.</summary>
    <updated>2026-07-06T09:30:00Z</updated>
  </entry>
</feed>
"""


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


def test_parse_rss2():
    items = parse_feed(RSS_XML, "https://example.com/rss", "Test Feed")
    assert len(items) == 2
    first = items[0]
    assert first.title == "NVDA guides Q3 revenue to $54B"
    assert first.link == "https://example.com/nvda"
    assert first.summary == "Beats $52B consensus."
    assert first.published_at == datetime.datetime(
        2026, 7, 6, 9, 0, tzinfo=datetime.timezone.utc
    )
    assert first.feed_name == "Test Feed"
    # Same guid+link => same hash; different items differ.
    assert first.guid_hash != items[1].guid_hash
    assert len(first.guid_hash) == 64


def test_parse_atom():
    items = parse_feed(ATOM_XML, "https://example.com/atom", "Atom Feed")
    assert len(items) == 1
    assert items[0].title == "AAPL announces buyback"
    assert items[0].link == "https://example.com/aapl"
    assert items[0].summary == "New $90B authorization."
    assert items[0].published_at is not None


def test_parse_malformed_returns_empty():
    assert parse_feed("<rss><channel><item>", "u", "Broken") == []
    assert parse_feed("not xml at all", "u", "Broken") == []


def test_fetch_all_feeds_stubbed_and_resilient():
    config = {
        "feeds": [
            {"name": "Good", "url": "https://good/rss", "category": "markets"},
            {"name": "Down", "url": "https://down/rss", "category": "markets"},
        ],
        "lookback_hours": 36,
        "max_items_per_feed": 1,
    }

    def http_get(url, **kwargs):
        if "down" in url:
            raise RuntimeError("connection refused")

        class Resp:
            text = RSS_XML

            def raise_for_status(self):
                pass

        return Resp()

    items = fetch_all_feeds(config, http_get=http_get)
    # Down feed skipped; good feed capped at max_items_per_feed.
    assert len(items) == 1
    assert items[0].feed_name == "Good"


def test_stage_news_items_dedupes(db):
    items = parse_feed(RSS_XML, "https://example.com/rss", "Test Feed")
    inserted = stage_news_items(db, items)
    assert inserted == 2
    # Re-staging the same items inserts nothing.
    assert stage_news_items(db, items) == 0
    assert db.query(NewsItem).count() == 2


def test_load_feeds_config_defaults(tmp_path, monkeypatch):
    import app.lib.briefing.feeds as feeds_mod

    monkeypatch.setattr(feeds_mod, "CONFIG_PATH", tmp_path / "feeds.json")
    config = load_feeds_config()
    assert config["feeds"], "default config must ship feeds"
    assert config["lookback_hours"] == DEFAULT_FEEDS_CONFIG["lookback_hours"]

    (tmp_path / "feeds.json").write_text(
        '{"feeds": [{"name": "Mine", "url": "https://mine/rss"}], "lookback_hours": 12}'
    )
    config = load_feeds_config()
    assert config["feeds"][0]["name"] == "Mine"
    assert config["lookback_hours"] == 12


def test_load_feeds_config_bad_json_falls_back(tmp_path, monkeypatch):
    import app.lib.briefing.feeds as feeds_mod

    monkeypatch.setattr(feeds_mod, "CONFIG_PATH", tmp_path / "feeds.json")
    (tmp_path / "feeds.json").write_text("{broken")
    config = load_feeds_config()
    assert config == DEFAULT_FEEDS_CONFIG

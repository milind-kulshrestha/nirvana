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


# ---------------------------------------------------------------------------
# #182 — freshness discipline + source tiering
# ---------------------------------------------------------------------------

from app.lib.briefing.feeds import source_tier_for  # noqa: E402

NOW = datetime.datetime(2026, 7, 6, 12, 0, tzinfo=datetime.timezone.utc)

FRESHNESS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item><title>Fresh</title><link>https://e/fresh</link>
    <pubDate>Mon, 06 Jul 2026 09:00:00 GMT</pubDate></item>
  <item><title>Stale</title><link>https://e/stale</link>
    <pubDate>Fri, 03 Jul 2026 09:00:00 GMT</pubDate></item>
  <item><title>Undated</title><link>https://e/undated</link></item>
  <item><title>Garbled</title><link>https://e/garbled</link>
    <pubDate>not a date</pubDate></item>
  <item><title>NaiveIso</title><link>https://e/naive</link>
    <pubDate>2026-07-06T11:00:00</pubDate></item>
</channel></rss>
"""


def _stub_get(xml):
    def http_get(url, **kwargs):
        class Resp:
            text = xml

            def raise_for_status(self):
                pass

        return Resp()

    return http_get


def test_parse_flags_missing_or_unparseable_date():
    items = {i.title: i for i in parse_feed(FRESHNESS_XML, "u", "F")}
    assert items["Undated"].published_missing is True
    assert items["Undated"].published_at is None
    assert items["Garbled"].published_missing is True
    assert items["Fresh"].published_missing is False


def test_fetch_applies_lookback_window():
    config = {"feeds": [{"name": "F", "url": "https://f/rss"}], "lookback_hours": 36}
    items = fetch_all_feeds(config, http_get=_stub_get(FRESHNESS_XML), now=NOW)
    titles = {i.title for i in items}
    # Inside window kept, older than lookback dropped, undated still staged.
    assert "Fresh" in titles
    assert "Stale" not in titles
    assert {"Undated", "Garbled"} <= titles


def test_fetch_compares_in_utc():
    """Naive `now` and naive feed dates are both treated as UTC."""
    config = {"feeds": [{"name": "F", "url": "https://f/rss"}], "lookback_hours": 2}
    naive_now = NOW.replace(tzinfo=None)
    items = fetch_all_feeds(config, http_get=_stub_get(FRESHNESS_XML), now=naive_now)
    titles = {i.title for i in items}
    assert "NaiveIso" in titles  # 11:00 UTC, 1h before noon
    assert "Fresh" not in titles  # 09:00 UTC, 3h before noon


def test_undated_item_staged_with_published_missing(db):
    config = {"feeds": [{"name": "F", "url": "https://f/rss"}], "lookback_hours": 36}
    items = fetch_all_feeds(config, http_get=_stub_get(FRESHNESS_XML), now=NOW)
    stage_news_items(db, items)
    row = db.query(NewsItem).filter_by(title="Undated").one()
    assert row.published_missing is True
    assert row.published_at is None
    fresh = db.query(NewsItem).filter_by(title="Fresh").one()
    assert fresh.published_missing is False


def test_source_tier_for_defaults_to_3():
    assert source_tier_for({"name": "x", "url": "u"}) == 3
    assert source_tier_for({"name": "x", "url": "u", "tier": 1}) == 1
    assert source_tier_for({"name": "x", "url": "u", "tier": "bogus"}) == 3


def test_staged_item_carries_feed_tier(db):
    config = {
        "feeds": [{"name": "Wire", "url": "https://w/rss", "tier": 1}],
        "lookback_hours": 36,
    }
    items = fetch_all_feeds(config, http_get=_stub_get(FRESHNESS_XML), now=NOW)
    stage_news_items(db, items)
    assert db.query(NewsItem).filter_by(title="Fresh").one().source_tier == 1


def test_news_item_tier_defaults_to_3(db):
    db.add(NewsItem(guid_hash="g", feed_name="f", feed_url="u", title="t", link="l"))
    db.commit()
    row = db.query(NewsItem).one()
    assert row.source_tier == 3
    assert row.published_missing is False


def test_default_feeds_are_tiered_and_cover_categories():
    feeds = DEFAULT_FEEDS_CONFIG["feeds"]
    assert all(f.get("tier") in (1, 2, 3, 4) and f.get("type") for f in feeds)
    cats = {f["category"] for f in feeds}
    assert {"markets", "macro", "commodities", "rates", "crypto"} <= cats


def test_legacy_feeds_json_without_tier_still_loads(tmp_path, monkeypatch):
    import app.lib.briefing.feeds as feeds_mod

    monkeypatch.setattr(feeds_mod, "CONFIG_PATH", tmp_path / "feeds.json")
    (tmp_path / "feeds.json").write_text(
        '{"feeds": [{"name": "Old", "url": "https://old/rss", "category": "markets"}]}'
    )
    config = load_feeds_config()
    items = fetch_all_feeds(config, http_get=_stub_get(FRESHNESS_XML), now=NOW)
    assert items and all(i.source_tier == 3 for i in items)

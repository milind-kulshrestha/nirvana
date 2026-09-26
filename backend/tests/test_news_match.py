"""News <-> holdings matcher + news_symbol_links (issue #183).

Deterministic linking of staged headlines to the user's watchlist/portfolio
symbols, and the symbol / holdings_only filters on get_news_items.
"""

import datetime
import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.builtin_tools import handle_get_news_items
from app.lib.agent.tool_protocol import ToolContext
from app.lib.briefing import news_match
from app.lib.briefing.feeds import FeedItem, stage_news_items
from app.lib.briefing.news_match import link_news_items, match_symbol, strip_name
from app.models.briefing import NewsItem, NewsSymbolLink
from app.models.portfolio_position import PortfolioPosition
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem

NAMES = {
    "AAPL": "Apple Inc.",
    "CAT": "Caterpillar Inc.",
    "NVDA": "NVIDIA Corporation",
    "F": "Ford Motor Company",
}


def fake_names(symbol):
    return NAMES.get(symbol)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    wl = Watchlist(id=1, user_id=1, name="Core")
    session.add(wl)
    session.add_all(
        [
            WatchlistItem(watchlist_id=1, symbol="aapl"),
            WatchlistItem(watchlist_id=1, symbol="CAT"),
            WatchlistItem(watchlist_id=1, symbol="F"),
        ]
    )
    session.add(PortfolioPosition(account_number="X1", symbol="NVDA"))
    session.commit()
    yield session
    session.close()


def _news(db, title, summary=None):
    now = datetime.datetime.utcnow()
    item = NewsItem(
        guid_hash=f"h-{title}",
        feed_name="Test",
        feed_url="https://t/rss",
        title=title,
        link=f"https://t/{title}",
        summary=summary,
        published_at=now,
        fetched_at=now,
    )
    db.add(item)
    db.commit()
    return item


# --- pure matcher ----------------------------------------------------------


def test_ticker_word_boundary_case_sensitive():
    assert match_symbol("AAPL beats estimates", "AAPL", None) == ("ticker", "AAPL")
    assert match_symbol("aapl beats estimates", "AAPL", None) is None
    assert match_symbol("New category of chips", "CAT", None) is None
    assert match_symbol("CATEGORY leaders", "CAT", None) is None
    assert match_symbol("CAT raises guidance", "CAT", None) == ("ticker", "CAT")


def test_one_char_ticker_never_ticker_matched():
    assert match_symbol("F shares jump", "F", None) is None
    assert match_symbol("Ford Motor recalls trucks", "F", "Ford Motor Company") == (
        "name",
        "ford motor",
    )


def test_name_substring_case_insensitive_after_stripping():
    assert strip_name("Apple Inc.") == "apple"
    assert strip_name("NVIDIA Corporation") == "nvidia"
    assert strip_name("The Coca-Cola Company") == "coca cola"
    assert strip_name("Alphabet Inc. Class A") == "alphabet"
    assert match_symbol("Apple unveils new iPhone", "AAPL", "Apple Inc.") == (
        "name",
        "apple",
    )
    assert match_symbol("Shares of COCA-COLA rise", "KO", "The Coca-Cola Company") == (
        "name",
        "coca cola",
    )


def test_short_stripped_name_skipped():
    assert strip_name("AT&T Inc.") is None
    assert match_symbol("at the open", "T", "AT&T Inc.") is None
    assert match_symbol("hp news", "HPQ", "HP Inc.") is None


def test_ticker_preferred_when_both_match():
    assert match_symbol("Apple (AAPL) rallies", "AAPL", "Apple Inc.") == (
        "ticker",
        "AAPL",
    )


# --- persistence -----------------------------------------------------------


def test_multi_symbol_headline_links_each_symbol(db):
    item = _news(db, "NVDA and Apple lead tech higher", summary="CAT flat")
    link_news_items(db, [item], user_id=1, company_name=fake_names)
    links = {
        (lk.symbol, lk.match_kind, lk.matched_text)
        for lk in db.query(NewsSymbolLink).all()
    }
    assert links == {
        ("NVDA", "ticker", "NVDA"),
        ("AAPL", "name", "apple"),
        ("CAT", "ticker", "CAT"),
    }


def test_relink_is_idempotent(db):
    item = _news(db, "AAPL and NVDA rally")
    link_news_items(db, [item], user_id=1, company_name=fake_names)
    link_news_items(db, [item], user_id=1, company_name=fake_names)
    assert db.query(NewsSymbolLink).count() == 2


def test_missing_or_erroring_name_falls_back_to_ticker_only(db):
    def boom(symbol):
        raise RuntimeError("provider down")

    item = _news(db, "AAPL beats; Nvidia also up")
    link_news_items(db, [item], user_id=1, company_name=boom)
    assert [lk.symbol for lk in db.query(NewsSymbolLink).all()] == ["AAPL"]


def test_default_company_name_reads_fundamentals_envelope(monkeypatch):
    envelopes = {
        "AAPL": {"data": {"company_name": "Apple Inc."}, "meta": {"error": None}},
        "BAD": {"data": None, "meta": {"error": "no data"}},
    }
    monkeypatch.setattr(
        news_match.market_data, "get_fundamentals", lambda s: envelopes[s]
    )
    assert news_match.company_name("AAPL") == "Apple Inc."
    assert news_match.company_name("BAD") is None


def test_stage_news_items_links_new_items(db, monkeypatch):
    monkeypatch.setattr(news_match, "company_name", fake_names)
    items = [
        FeedItem(
            guid_hash="g1",
            feed_name="T",
            feed_url="https://t/rss",
            title="NVDA guides higher",
            link="https://t/1",
            summary=None,
            published_at=None,
        )
    ]
    assert stage_news_items(db, items, user_id=1) == 1
    assert [lk.symbol for lk in db.query(NewsSymbolLink).all()] == ["NVDA"]


# --- get_news_items filters -------------------------------------------------


@pytest.mark.asyncio
async def test_get_news_items_symbol_and_holdings_filters(db):
    nvda = _news(db, "NVDA guides higher")
    _news(db, "Fed holds rates")
    msft = _news(db, "Microsoft cloud grows")
    link_news_items(db, [nvda], user_id=1, company_name=fake_names)
    # A link to a symbol outside the user's holdings.
    db.add(
        NewsSymbolLink(
            news_item_id=msft.id, symbol="MSFT", match_kind="name", matched_text="x"
        )
    )
    db.commit()
    ctx = ToolContext(db=db, user_id=1)

    everything = await handle_get_news_items({}, ctx)
    assert everything.output["count"] == 3

    by_symbol = await handle_get_news_items({"symbol": "nvda"}, ctx)
    assert [i["title"] for i in by_symbol.output["items"]] == ["NVDA guides higher"]

    held = await handle_get_news_items({"holdings_only": True}, ctx)
    assert [i["title"] for i in held.output["items"]] == ["NVDA guides higher"]


# --- migration ---------------------------------------------------------------


def test_migration_creates_news_symbol_links(tmp_path, monkeypatch):
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    url = f"sqlite:///{tmp_path / 'migrate.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.stamp(cfg, "c4a1f2d3e5b6")
    command.upgrade(cfg, "f3b8c4d5e6a7")

    insp = inspect(create_engine(url))
    cols = {c["name"] for c in insp.get_columns("news_symbol_links")}
    assert {"id", "news_item_id", "symbol", "match_kind", "matched_text"} <= cols
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("news_symbol_links")}
    assert ("news_item_id", "symbol") in uniques

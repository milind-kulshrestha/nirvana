"""Tests for the briefing agent tools (issue #98, Phase 2).

Covers get_news_items lookback filtering, get_signal_history ordering/limit,
and record_signals' running-run binding + server-side vague-item rejection.
"""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.builtin_tools import (
    handle_get_news_items,
    handle_get_signal_history,
    handle_record_signals,
)
from app.lib.agent.tool_protocol import ToolContext
from app.models.briefing import BriefingRun, NewsItem, Signal
from app.models.user import User

TODAY = datetime.date(2026, 7, 6)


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


@pytest.fixture
def ctx(db):
    return ToolContext(db=db, user_id=1)


def _news(db, title, hours_ago, **kw):
    now = datetime.datetime.utcnow()
    item = NewsItem(
        guid_hash=f"h-{title}",
        feed_name="Test",
        feed_url="https://t/rss",
        title=title,
        link=f"https://t/{title}",
        published_at=now - datetime.timedelta(hours=hours_ago),
        fetched_at=now - datetime.timedelta(hours=hours_ago),
        **kw,
    )
    db.add(item)
    db.commit()
    return item


def _run(db, status="running", run_date=TODAY, user_id=1):
    run = BriefingRun(user_id=user_id, run_date=run_date, status=status)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


GOOD_SIGNAL = {
    "subject": "NVDA",
    "subject_type": "symbol",
    "signal_type": "guidance",
    "evidence": "NVDA guided Q3 revenue to $54B vs $52B consensus",
    "source_name": "Reuters",
    "source_url": "https://t/nvda",
    "confidence": 0.8,
    "score": 85,
    "why_now": "Guidance raised above consensus today.",
    "recommended_move": "dig-deeper",
    "included_in_briefing": True,
}


@pytest.mark.asyncio
async def test_get_news_items_respects_lookback(ctx, db):
    _news(db, "fresh", hours_ago=2)
    _news(db, "stale", hours_ago=48)
    result = await handle_get_news_items({"lookback_hours": 36}, ctx)
    assert result.error is None
    titles = [i["title"] for i in result.output["items"]]
    assert titles == ["fresh"]


@pytest.mark.asyncio
async def test_get_news_items_excludes_undated(ctx, db):
    """#182: an undated item (published_missing) is never in a recency window,
    even though its fetched_at is recent."""
    _news(db, "fresh", hours_ago=2)
    undated = _news(db, "undated", hours_ago=1, published_missing=True)
    undated.published_at = None
    db.commit()
    result = await handle_get_news_items({"lookback_hours": 36}, ctx)
    titles = [i["title"] for i in result.output["items"]]
    assert titles == ["fresh"]


@pytest.mark.asyncio
async def test_record_signals_requires_running_run(ctx):
    result = await handle_record_signals({"signals": [GOOD_SIGNAL]}, ctx)
    assert result.error is not None


@pytest.mark.asyncio
async def test_record_signals_inserts_and_rejects_vague(ctx, db):
    run = _run(db)
    vague = {**GOOD_SIGNAL, "subject": "SPY", "evidence": "stocks moved"}
    no_source = {**GOOD_SIGNAL, "subject": "QQQ", "source_name": None}
    result = await handle_record_signals(
        {"signals": [GOOD_SIGNAL, vague, no_source]}, ctx
    )
    assert result.error is None
    assert result.output["recorded"] == 1
    assert len(result.output["rejected"]) == 2

    rows = db.query(Signal).all()
    assert len(rows) == 1
    assert rows[0].run_id == run.id
    assert rows[0].run_date == run.run_date
    assert rows[0].user_id == 1


@pytest.mark.asyncio
async def test_get_signal_history_orders_and_limits(ctx, db):
    run = _run(db)
    for i in range(7):
        db.add(
            Signal(
                user_id=1,
                run_id=run.id,
                run_date=TODAY - datetime.timedelta(days=i),
                subject="NVDA",
                subject_type="symbol",
                signal_type="guidance",
                evidence=f"evidence number {i} long enough to pass checks",
                score=50 + i,
                included_in_briefing=(i % 2 == 0),
                outcome_note="went up 5%" if i == 3 else None,
            )
        )
    db.add(
        Signal(
            user_id=1,
            run_id=run.id,
            run_date=TODAY,
            subject="AAPL",
            subject_type="symbol",
            signal_type="earnings",
            evidence="AAPL other-subject row must not appear",
        )
    )
    db.commit()

    result = await handle_get_signal_history({"subject": "nvda"}, ctx)
    assert result.error is None
    hist = result.output["signals"]
    assert len(hist) == 5  # default limit
    dates = [h["run_date"] for h in hist]
    assert dates == sorted(dates, reverse=True)
    assert all(h["subject"] == "NVDA" for h in hist)
    assert any(h["outcome_note"] for h in hist)


@pytest.mark.asyncio
async def test_briefing_tools_registered():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tool_protocol import ToolClassification

    registry = build_builtin_registry()
    news = registry.get("get_news_items")
    history = registry.get("get_signal_history")
    record = registry.get("record_signals")
    assert news.classification == ToolClassification.READ
    assert history.classification == ToolClassification.READ
    assert record.classification == ToolClassification.WRITE

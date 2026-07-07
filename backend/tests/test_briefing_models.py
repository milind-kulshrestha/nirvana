"""Tests for the briefing data models (issue #98, Phase 1).

Mirrors test_alert_migration.py: tables create via metadata, the
(user_id, run_date) unique guard holds, and guid_hash dedupes news items.
"""

import datetime

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.briefing import BriefingRun, NewsItem, Signal
from app.models.user import User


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


def test_tables_created(db):
    insp = inspect(db.get_bind())
    tables = set(insp.get_table_names())
    assert {"briefing_runs", "signals", "news_items"} <= tables


def test_briefing_run_unique_per_user_per_day(db):
    today = datetime.date(2026, 7, 6)
    db.add(BriefingRun(user_id=1, run_date=today, status="running"))
    db.commit()
    db.add(BriefingRun(user_id=1, run_date=today, status="running"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_news_item_guid_hash_unique(db):
    db.add(
        NewsItem(
            guid_hash="abc",
            feed_name="Reuters",
            feed_url="https://example.com/rss",
            title="NVDA guides up",
            link="https://example.com/1",
        )
    )
    db.commit()
    db.add(
        NewsItem(
            guid_hash="abc",
            feed_name="Reuters",
            feed_url="https://example.com/rss",
            title="dupe",
            link="https://example.com/1",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_signal_row_roundtrip(db):
    run = BriefingRun(user_id=1, run_date=datetime.date(2026, 7, 6), status="running")
    db.add(run)
    db.commit()
    sig = Signal(
        user_id=1,
        run_id=run.id,
        run_date=run.run_date,
        subject="NVDA",
        subject_type="symbol",
        signal_type="guidance",
        evidence="NVDA guided Q3 revenue to $54B vs $52B consensus",
        source_name="Reuters",
        source_url="https://example.com/1",
        confidence=0.8,
        score=85,
        why_now="Guidance raised above consensus today.",
        recommended_move="dig-deeper",
        included_in_briefing=True,
    )
    db.add(sig)
    db.commit()
    got = db.query(Signal).one()
    assert got.subject == "NVDA"
    assert got.score == 85
    assert got.outcome_note is None

"""Tests for the CalendarEvent model + calendar_events schema."""

import datetime

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.calendar_event import CalendarEvent  # register with Base.metadata


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_create_and_retrieve_event(db):
    ev = CalendarEvent(
        event_type="macro",
        title="Consumer Price Index",
        event_date=datetime.date(2026, 7, 10),
        importance="high",
        source="fred",
    )
    db.add(ev)
    db.commit()

    row = db.query(CalendarEvent).filter_by(title="Consumer Price Index").first()
    assert row is not None
    assert row.event_type == "macro"
    assert row.event_date == datetime.date(2026, 7, 10)
    assert row.importance == "high"
    assert row.source == "fred"
    assert row.ticker is None
    assert row.created_at is not None
    assert row.updated_at is not None


def test_importance_defaults_to_medium(db):
    ev = CalendarEvent(
        event_type="earnings",
        title="AAPL Earnings",
        event_date=datetime.date(2026, 7, 30),
        ticker="AAPL",
        source="nasdaq",
    )
    db.add(ev)
    db.commit()
    assert ev.importance == "medium"


def test_meta_json_roundtrips_dict(db):
    ev = CalendarEvent(
        event_type="earnings",
        title="AAPL Earnings",
        event_date=datetime.date(2026, 7, 30),
        ticker="AAPL",
        source="nasdaq",
        meta_json={"eps_estimate": 1.23, "eps_actual": 1.30, "time": "AMC"},
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    assert ev.meta_json["eps_estimate"] == 1.23
    assert ev.meta_json["time"] == "AMC"


def test_unique_constraint_on_type_title_date_ticker(db):
    from sqlalchemy.exc import IntegrityError

    common = dict(
        event_type="earnings",
        title="AAPL Earnings",
        event_date=datetime.date(2026, 7, 30),
        ticker="AAPL",
        source="nasdaq",
    )
    db.add(CalendarEvent(**common))
    db.commit()
    db.add(CalendarEvent(**common))
    with pytest.raises(IntegrityError):
        db.commit()


def test_indexes_present(db):
    insp = inspect(db.get_bind())
    index_cols = {
        tuple(ix["column_names"]) for ix in insp.get_indexes("calendar_events")
    }
    assert ("event_date",) in index_cols
    assert ("event_type",) in index_cols
    assert ("ticker",) in index_cols

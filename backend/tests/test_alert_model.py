"""Tests for the Alert model + alerts schema (issue #77)."""

import datetime

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.alert import Alert  # register with Base.metadata
from app.models.user import User  # noqa: F401 — alerts.user_id FKs users


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    user = User(id=1, email="local@nirvana.app", password_hash="x")
    session.add(user)
    session.commit()
    yield session
    session.close()


def test_create_and_retrieve_alert(db):
    alert = Alert(
        user_id=1,
        symbol="AAPL",
        condition_type="price_above",
        params={"threshold": 200.0},
        message="AAPL above 200",
    )
    db.add(alert)
    db.commit()

    row = db.query(Alert).filter_by(symbol="AAPL").first()
    assert row is not None
    assert row.user_id == 1
    assert row.condition_type == "price_above"
    assert row.params["threshold"] == 200.0
    assert row.message == "AAPL above 200"
    assert row.created_at is not None


def test_status_defaults_to_armed(db):
    alert = Alert(
        user_id=1,
        symbol="MSFT",
        condition_type="price_below",
        params={"threshold": 300.0},
    )
    db.add(alert)
    db.commit()
    assert alert.status == "armed"


def test_repeat_defaults_to_false(db):
    alert = Alert(
        user_id=1,
        symbol="MSFT",
        condition_type="price_below",
        params={"threshold": 300.0},
    )
    db.add(alert)
    db.commit()
    assert alert.repeat is False


def test_last_triggered_at_nullable(db):
    alert = Alert(
        user_id=1,
        symbol="NVDA",
        condition_type="price_above",
        params={"threshold": 1000.0},
    )
    db.add(alert)
    db.commit()
    assert alert.last_triggered_at is None

    alert.status = "triggered"
    alert.last_triggered_at = datetime.datetime(2026, 6, 28, 12, 0, 0)
    db.commit()
    db.refresh(alert)
    assert alert.last_triggered_at == datetime.datetime(2026, 6, 28, 12, 0, 0)


def test_params_roundtrips_dict(db):
    alert = Alert(
        user_id=1,
        symbol="TSLA",
        condition_type="price_above",
        params={"threshold": 250.0, "extra": "ignored"},
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    assert alert.params["threshold"] == 250.0
    assert alert.params["extra"] == "ignored"


def test_user_id_indexed(db):
    insp = inspect(db.get_bind())
    indexed_cols = {tuple(ix["column_names"]) for ix in insp.get_indexes("alerts")}
    assert ("user_id",) in indexed_cols

"""Tests for alert list/update/delete service functions (issue #81).

Mirrors ``create_alert``'s validation seam: these functions are the single seam
through which the alerts REST router lists, edits, and deletes rows. All are
scoped to a ``user_id`` — a caller can never touch another user's alert.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.alerts.service import (
    AlertNotFoundError,
    create_alert,
    delete_alert,
    list_alerts,
    update_alert,
)
from app.models.alert import Alert
from app.models.user import User


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="a@nirvana.app", password_hash="x"))
    session.add(User(id=2, email="b@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


def _seed(db, user_id=1, **overrides):
    kwargs = dict(
        symbol="AAPL",
        condition_type="price_above",
        params={"threshold": 200.0},
    )
    kwargs.update(overrides)
    return create_alert(db, user_id=user_id, **kwargs)


# --- list_alerts ---------------------------------------------------------------


def test_list_returns_only_current_users_alerts(db):
    _seed(db, user_id=1, symbol="AAPL")
    _seed(db, user_id=2, symbol="MSFT")
    rows = list_alerts(db, user_id=1)
    assert [r.symbol for r in rows] == ["AAPL"]


def test_list_empty_when_user_has_no_alerts(db):
    _seed(db, user_id=2)
    assert list_alerts(db, user_id=1) == []


# --- update_alert --------------------------------------------------------------


def test_update_edits_params_message_and_repeat(db):
    alert = _seed(db, user_id=1, message="old", repeat=False)
    updated = update_alert(
        db,
        user_id=1,
        alert_id=alert.id,
        params={"threshold": 250.0},
        message="new",
        repeat=True,
    )
    assert updated.params == {"threshold": 250.0}
    assert updated.message == "new"
    assert updated.repeat is True


def test_update_rearm_moves_triggered_back_to_armed(db):
    alert = _seed(db, user_id=1)
    alert.status = "triggered"
    db.commit()
    updated = update_alert(db, user_id=1, alert_id=alert.id, rearm=True)
    assert updated.status == "armed"


def test_update_validates_new_params_against_evaluator(db):
    alert = _seed(db, user_id=1)
    with pytest.raises(ValueError):
        update_alert(db, user_id=1, alert_id=alert.id, params={"threshold": "abc"})


def test_update_other_users_alert_raises_not_found(db):
    alert = _seed(db, user_id=2)
    with pytest.raises(AlertNotFoundError):
        update_alert(db, user_id=1, alert_id=alert.id, message="x")


def test_update_partial_leaves_untouched_fields(db):
    alert = _seed(db, user_id=1, message="keep", repeat=True)
    updated = update_alert(db, user_id=1, alert_id=alert.id, params={"threshold": 5.0})
    assert updated.message == "keep"
    assert updated.repeat is True


# --- delete_alert --------------------------------------------------------------


def test_delete_removes_row(db):
    alert = _seed(db, user_id=1)
    delete_alert(db, user_id=1, alert_id=alert.id)
    assert db.query(Alert).filter_by(id=alert.id).first() is None


def test_delete_other_users_alert_raises_not_found(db):
    alert = _seed(db, user_id=2)
    with pytest.raises(AlertNotFoundError):
        delete_alert(db, user_id=1, alert_id=alert.id)

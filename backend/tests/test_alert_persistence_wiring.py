"""Wiring the agent's alert tools to real Alert persistence (issue #79).

Covers the two advertised paths — ``propose_action(create_alert)`` via the
ActionExecutor and the ``create_monitor`` tool handler — landing real ``Alert``
rows (no canned string), plus StateLog audit and condition validation.
"""

import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.alerts.service import create_alert as create_alert_row
from app.models.alert import Alert
from app.models.pending_action import PendingAction
from app.models.state_log import StateLog
from app.models.user import User
from app.services.action_executor import ActionExecutor


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


def _pending_create_alert(db, payload):
    action = PendingAction(
        user_id=1,
        conversation_id=1,
        action_type="create_alert",
        action_payload=payload,
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)
    return action


# --- service layer -------------------------------------------------------------


def test_service_create_alert_persists_row(db):
    alert = create_alert_row(
        db,
        user_id=1,
        symbol="aapl",
        condition_type="price_above",
        params={"threshold": 200.0},
    )
    assert alert.id is not None
    assert alert.symbol == "AAPL"  # normalized upper
    assert alert.status == "armed"


def test_service_rejects_unknown_condition(db):
    from app.lib.alerts.registry import UnknownConditionError

    with pytest.raises(UnknownConditionError):
        create_alert_row(db, user_id=1, symbol="AAPL", condition_type="nope", params={})


def test_service_validates_params(db):
    with pytest.raises(ValueError):
        create_alert_row(
            db, user_id=1, symbol="AAPL", condition_type="price_above", params={}
        )


# --- propose_action(create_alert) via ActionExecutor ---------------------------


def test_execute_create_alert_writes_real_row(db):
    action = _pending_create_alert(
        db,
        {
            "symbol": "AAPL",
            "condition": "above",
            "threshold": 200.0,
            "message": "AAPL above 200",
        },
    )

    result = asyncio.run(ActionExecutor(db, user_id=1).execute(action.id))
    assert result.get("success") is True
    # No canned placeholder string.
    assert "future update" not in str(result).lower()

    row = db.query(Alert).filter_by(user_id=1, symbol="AAPL").one()
    assert row.condition_type == "price_above"
    assert row.params["threshold"] == 200.0
    assert row.message == "AAPL above 200"
    assert row.status == "armed"

    db.refresh(action)
    assert action.status == "executed"


def test_execute_create_alert_logs_state(db):
    action = _pending_create_alert(
        db, {"symbol": "MSFT", "condition": "below", "threshold": 300.0}
    )
    asyncio.run(ActionExecutor(db, user_id=1).execute(action.id))

    logs = db.query(StateLog).filter_by(user_id=1, action_type="create_alert").all()
    assert len(logs) == 1
    assert logs[0].pending_action_id == action.id


def test_execute_create_alert_repeat_flag(db):
    action = _pending_create_alert(
        db,
        {"symbol": "NVDA", "condition": "above", "threshold": 1000.0, "repeat": True},
    )
    asyncio.run(ActionExecutor(db, user_id=1).execute(action.id))
    row = db.query(Alert).filter_by(symbol="NVDA").one()
    assert row.repeat is True


def test_execute_create_alert_unknown_condition_rejected(db):
    action = _pending_create_alert(
        db, {"symbol": "AAPL", "condition": "sideways", "threshold": 200.0}
    )
    result = asyncio.run(ActionExecutor(db, user_id=1).execute(action.id))
    assert "error" in result
    assert db.query(Alert).count() == 0
    db.refresh(action)
    assert action.status == "rejected"


# --- create_monitor tool handler ----------------------------------------------


def test_create_monitor_handler_persists_alert(db):
    from app.lib.agent.builtin_tools import handle_create_monitor
    from app.lib.agent.tool_protocol import ToolContext

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)
    result = asyncio.run(
        handle_create_monitor(
            {"symbol": "TSLA", "condition": "below", "threshold": 150.0}, ctx
        )
    )
    assert result.error is None

    row = db.query(Alert).filter_by(symbol="TSLA").one()
    assert row.condition_type == "price_below"
    assert row.params["threshold"] == 150.0
    assert row.status == "armed"
    assert result.output["alert_id"] == row.id

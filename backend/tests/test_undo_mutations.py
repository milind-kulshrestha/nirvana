import asyncio
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.permissions import Ask, resolve
from app.lib.agent.state_log import record
from app.lib.agent.tool_protocol import MutationTrigger, ToolClassification
from app.models.conversation import Conversation
from app.models.etf_custom_symbol import EtfCustomSymbol
from app.models.pending_action import PendingAction
from app.models.state_log import StateLog
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.services.action_executor import ActionExecutor


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="undo@test.com", password_hash="x"))
    session.add(Conversation(id=1, user_id=1, title="Undo"))
    session.commit()
    yield session
    session.close()


def execute_action(db, action_type, tool_input, trigger="user_turn"):
    payload = {"tool_input": tool_input}
    if trigger is not None:
        payload["trigger"] = trigger
    action = PendingAction(
        user_id=1,
        conversation_id=1,
        action_type=action_type,
        action_payload=payload,
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)
    return asyncio.run(ActionExecutor(db, user_id=1).execute(action.id))


def undo_last_action(db, trigger="user_turn"):
    return execute_action(db, "undo_last_action", {}, trigger=trigger)


def parse_result(result):
    return json.loads(result["result"])


def test_undo_watchlist_add_restores_before_snapshot_and_appends_audit(db):
    watchlist = Watchlist(user_id=1, name="Tech")
    db.add(watchlist)
    db.commit()
    db.refresh(watchlist)

    result = execute_action(
        db,
        "watchlist",
        {"operation": "add", "watchlist_id": watchlist.id, "symbol": "AAPL"},
    )
    assert result["success"] is True
    assert db.query(WatchlistItem).filter_by(watchlist_id=watchlist.id).count() == 1

    original = db.query(StateLog).one()
    assert original.before_json == {
        "id": watchlist.id,
        "name": "Tech",
        "items": [],
    }
    assert original.after_json["entity"] == "watchlist"
    assert original.after_json["after"]["items"] == ["AAPL"]

    result = undo_last_action(db)

    assert parse_result(result)["status"] == "undone"
    assert db.query(WatchlistItem).filter_by(watchlist_id=watchlist.id).count() == 0
    logs = db.query(StateLog).order_by(StateLog.id).all()
    assert [entry.id for entry in logs] == [original.id, original.id + 1]
    assert logs[0].action_type == "watchlist"
    assert logs[1].action_type == "undo_last_action"
    assert logs[1].after_json["after"]["target_state_log_id"] == original.id
    assert logs[1].trigger == MutationTrigger.USER_TURN.value


def test_undo_watchlist_remove_recreates_removed_item(db):
    watchlist = Watchlist(user_id=1, name="Tech")
    db.add(watchlist)
    db.commit()
    db.refresh(watchlist)
    db.add(WatchlistItem(watchlist_id=watchlist.id, symbol="MSFT"))
    db.commit()

    execute_action(
        db,
        "watchlist",
        {"operation": "remove", "watchlist_id": watchlist.id, "symbol": "MSFT"},
    )
    assert db.query(WatchlistItem).filter_by(watchlist_id=watchlist.id).count() == 0

    undo_last_action(db)

    restored = db.query(WatchlistItem).filter_by(watchlist_id=watchlist.id).one()
    assert restored.symbol == "MSFT"


def test_undo_watchlist_create_deletes_created_watchlist(db):
    execute_action(
        db,
        "watchlist",
        {"operation": "create", "name": "Semis", "symbols": ["NVDA", "AMD"]},
    )
    created = db.query(Watchlist).filter_by(name="Semis").one()
    assert sorted(item.symbol for item in created.items) == ["AMD", "NVDA"]

    undo_last_action(db)

    assert db.query(Watchlist).filter_by(name="Semis").count() == 0


def test_undo_watchlist_delete_recreates_watchlist_and_items(db):
    watchlist = Watchlist(user_id=1, name="Income")
    db.add(watchlist)
    db.commit()
    db.refresh(watchlist)
    db.add_all(
        [
            WatchlistItem(watchlist_id=watchlist.id, symbol="SCHD"),
            WatchlistItem(watchlist_id=watchlist.id, symbol="VYM"),
        ]
    )
    db.commit()
    watchlist_id = watchlist.id

    execute_action(
        db,
        "watchlist",
        {"operation": "delete", "watchlist_id": watchlist_id},
    )
    assert db.query(Watchlist).filter_by(id=watchlist_id).count() == 0

    undo_last_action(db)

    restored = db.query(Watchlist).filter_by(id=watchlist_id, user_id=1).one()
    assert restored.name == "Income"
    assert sorted(item.symbol for item in restored.items) == ["SCHD", "VYM"]


@pytest.mark.parametrize(
    ("action_type", "starts_present", "present_after_action", "present_after_undo"),
    [
        ("add_etf_symbol", False, True, False),
        ("remove_etf_symbol", True, False, True),
    ],
)
def test_undo_etf_mutation_restores_before_snapshot(
    db, action_type, starts_present, present_after_action, present_after_undo
):
    if starts_present:
        db.add(EtfCustomSymbol(symbol="QQQ"))
        db.commit()

    execute_action(db, action_type, {"symbol": "QQQ"})
    assert (
        db.query(EtfCustomSymbol).filter_by(symbol="QQQ").count() == 1
    ) is present_after_action

    undo_last_action(db)

    assert (
        db.query(EtfCustomSymbol).filter_by(symbol="QQQ").count() == 1
    ) is present_after_undo


def test_undo_of_already_undone_action_reports_no_op(db):
    execute_action(db, "add_etf_symbol", {"symbol": "SPY"})
    first_undo = undo_last_action(db)
    assert parse_result(first_undo)["status"] == "undone"

    second_undo = undo_last_action(db)

    output = parse_result(second_undo)
    assert output["status"] == "no_op"
    assert "already been undone" in output["message"]
    assert db.query(EtfCustomSymbol).filter_by(symbol="SPY").count() == 0


def test_non_invertible_latest_action_reports_clearly_without_guessing(db):
    execute_action(db, "add_etf_symbol", {"symbol": "SPY"})
    record(
        db,
        user_id=1,
        conversation_id=1,
        action_type="save_view",
        before_snapshot={"slug": "old"},
        after_snapshot={"slug": "new"},
        trigger=MutationTrigger.USER_TURN,
    )

    result = undo_last_action(db)

    assert result["error"] == "Action type 'save_view' is not invertible."
    assert db.query(EtfCustomSymbol).filter_by(symbol="SPY").count() == 1
    assert db.query(StateLog).filter_by(action_type="save_view").count() == 1


def test_undo_tool_is_destructive_and_defaults_to_ask():
    from app.lib.agent.builtin_tools import build_builtin_registry

    tool = build_builtin_registry().get("undo_last_action")

    assert tool.classification == ToolClassification.DESTRUCTIVE
    assert isinstance(resolve(tool, {}, config={}), Ask)


def test_undo_without_trigger_is_blocked_before_mutation(db):
    execute_action(db, "add_etf_symbol", {"symbol": "DIA"})

    result = undo_last_action(db, trigger=None)

    assert result["rule"] == "trigger_provenance"
    assert "Mutation blocked" in result["error"]
    assert db.query(EtfCustomSymbol).filter_by(symbol="DIA").count() == 1


def test_undo_rolls_back_when_its_audit_entry_cannot_be_written(db, monkeypatch):
    from app.lib.agent import state_log

    execute_action(db, "add_etf_symbol", {"symbol": "IWM"})
    real_record = state_log.record

    def fail_undo_audit(*args, **kwargs):
        if (
            kwargs.get("action_type") == "undo_last_action"
            and kwargs.get("before_snapshot") is not None
        ):
            raise RuntimeError("audit unavailable")
        return real_record(*args, **kwargs)

    monkeypatch.setattr(state_log, "record", fail_undo_audit)

    result = undo_last_action(db)

    assert result["error"] == "audit unavailable"
    assert db.query(EtfCustomSymbol).filter_by(symbol="IWM").count() == 1
    assert db.query(StateLog).filter_by(action_type="add_etf_symbol").count() == 1
    assert db.query(StateLog).filter_by(action_type="undo_last_action").count() == 1


def test_failed_undo_can_be_retried(db, monkeypatch):
    from app.lib.agent import state_log

    execute_action(db, "add_etf_symbol", {"symbol": "IWM"})
    real_record = state_log.record

    def fail_undo_audit(*args, **kwargs):
        if (
            kwargs.get("action_type") == "undo_last_action"
            and kwargs.get("before_snapshot") is not None
        ):
            raise RuntimeError("audit unavailable")
        return real_record(*args, **kwargs)

    monkeypatch.setattr(state_log, "record", fail_undo_audit)
    failed_undo = undo_last_action(db)
    monkeypatch.setattr(state_log, "record", real_record)

    retry = parse_result(undo_last_action(db))

    assert failed_undo["error"] == "audit unavailable"
    assert retry["status"] == "undone"
    assert "already been undone" not in retry["message"]
    assert db.query(EtfCustomSymbol).filter_by(symbol="IWM").count() == 0
    assert db.query(StateLog).filter_by(action_type="undo_last_action").count() == 2

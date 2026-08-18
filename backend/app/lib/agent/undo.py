from collections.abc import Callable

from sqlalchemy.orm import Session

from app.lib.agent.state_patch import PatchOp, StatePatch
from app.models.etf_custom_symbol import EtfCustomSymbol
from app.models.state_log import StateLog
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem


class UndoError(ValueError):
    pass


def watchlist_snapshot(watchlist: Watchlist) -> dict:
    return {
        "id": watchlist.id,
        "name": watchlist.name,
        "items": sorted(item.symbol for item in watchlist.items),
    }


def etf_snapshot(symbol: str, present: bool) -> dict:
    return {"symbol": symbol, "present": present}


def _state_patch(entry: StateLog, entity: str) -> dict:
    patch = entry.after_json
    if not isinstance(patch, dict) or patch.get("entity") != entity:
        raise UndoError(
            f"StateLog entry {entry.id} does not contain an invertible {entity} snapshot."
        )
    return patch


def _validated_watchlist_snapshot(snapshot: object, entry_id: int) -> dict:
    if not isinstance(snapshot, dict):
        raise UndoError(
            f"StateLog entry {entry_id} does not contain an invertible watchlist snapshot."
        )
    if not isinstance(snapshot.get("id"), int) or not isinstance(
        snapshot.get("name"), str
    ):
        raise UndoError(
            f"StateLog entry {entry_id} does not contain an invertible watchlist snapshot."
        )
    items = snapshot.get("items")
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise UndoError(
            f"StateLog entry {entry_id} does not contain an invertible watchlist snapshot."
        )
    return snapshot


def _apply_watchlist_inverse(db: Session, user_id: int, entry: StateLog) -> list[str]:
    patch = _state_patch(entry, "watchlist")
    before = entry.before_json
    after = patch.get("after")
    reference = before if before is not None else after
    reference = _validated_watchlist_snapshot(reference, entry.id)
    watchlist_id = reference["id"]
    current = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()

    if before is None:
        if current is not None and current.user_id != user_id:
            raise UndoError("The watchlist snapshot belongs to another user.")
        if current is not None:
            db.delete(current)
        db.flush()
        return ["watchlists"]

    before = _validated_watchlist_snapshot(before, entry.id)
    if current is not None and current.user_id != user_id:
        raise UndoError("The watchlist snapshot belongs to another user.")
    if current is None:
        current = Watchlist(id=before["id"], user_id=user_id, name=before["name"])
        db.add(current)
        db.flush()
    else:
        current.name = before["name"]
        for item in list(current.items):
            db.delete(item)
        db.flush()

    for symbol in before["items"]:
        db.add(WatchlistItem(watchlist_id=current.id, symbol=symbol))
    db.flush()
    return ["watchlists"]


def _apply_etf_inverse(db: Session, user_id: int, entry: StateLog) -> list[str]:
    patch = _state_patch(entry, "etf_custom_symbol")
    before = entry.before_json
    if not isinstance(before, dict):
        raise UndoError(
            f"StateLog entry {entry.id} does not contain an invertible ETF snapshot."
        )
    symbol = before.get("symbol")
    present = before.get("present")
    if not isinstance(symbol, str) or not isinstance(present, bool):
        raise UndoError(
            f"StateLog entry {entry.id} does not contain an invertible ETF snapshot."
        )

    current = db.query(EtfCustomSymbol).filter_by(symbol=symbol).first()
    if present and current is None:
        db.add(EtfCustomSymbol(symbol=symbol))
    elif not present and current is not None:
        db.delete(current)
    db.flush()
    return ["etf"]


InverseApplier = Callable[[Session, int, StateLog], list[str]]
INVERSE_APPLIERS: dict[str, InverseApplier] = {
    "watchlist": _apply_watchlist_inverse,
    "add_etf_symbol": _apply_etf_inverse,
    "remove_etf_symbol": _apply_etf_inverse,
}


def undo_last_action(
    db: Session, *, user_id: int, conversation_id: int | None
) -> tuple[dict, StatePatch | None]:
    query = db.query(StateLog).filter(StateLog.user_id == user_id)
    if conversation_id is not None:
        query = query.filter(StateLog.conversation_id == conversation_id)
    target = query.order_by(StateLog.applied_at.desc(), StateLog.id.desc()).first()
    while (
        target is not None
        and target.action_type == "undo_last_action"
        and isinstance(target.after_json, dict)
        and target.after_json.get("status") in {"failed", "rejected"}
    ):
        query = query.filter(StateLog.id != target.id)
        target = query.order_by(StateLog.applied_at.desc(), StateLog.id.desc()).first()
    if target is None:
        raise UndoError("No agent mutation is available to undo.")
    if target.action_type == "undo_last_action":
        return (
            {
                "status": "no_op",
                "message": "The last action has already been undone.",
                "undone_action_type": None,
                "target_state_log_id": None,
                "resources": [],
            },
            None,
        )

    applier = INVERSE_APPLIERS.get(target.action_type)
    if applier is None:
        raise UndoError(f"Action type '{target.action_type}' is not invertible.")
    resources = applier(db, user_id, target)
    output = {
        "status": "undone",
        "message": f"Undid the last {target.action_type} mutation.",
        "undone_action_type": target.action_type,
        "target_state_log_id": target.id,
        "resources": resources,
    }
    patch = StatePatch(
        op=PatchOp.UPDATE,
        entity="undo",
        before=target.after_json,
        payload={
            "status": "undone",
            "target_state_log_id": target.id,
            "target_action_type": target.action_type,
            "restored": target.before_json,
            "resources": resources,
        },
    )
    return output, patch

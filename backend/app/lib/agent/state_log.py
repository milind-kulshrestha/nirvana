"""Append-only state log for mutation auditing."""
from typing import Optional

from sqlalchemy.orm import Session

from app.lib.agent.tool_protocol import MutationTrigger
from app.models.state_log import StateLog


def record(
    db: Session,
    *,
    user_id: int,
    conversation_id: Optional[int],
    action_type: str,
    before_snapshot: Optional[dict],
    after_snapshot: Optional[dict],
    pending_action_id: Optional[int] = None,
    source: str = "harness",
    trigger: MutationTrigger | str | None = None,
) -> StateLog:
    """Create and commit a StateLog entry. Single choke-point for all mutation logging."""
    entry = StateLog(
        user_id=user_id,
        conversation_id=conversation_id,
        action_type=action_type,
        before_json=before_snapshot,
        after_json=after_snapshot,
        pending_action_id=pending_action_id,
        source=source,
        trigger=trigger.value if isinstance(trigger, MutationTrigger) else trigger,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_log_entries(
    db: Session,
    *,
    user_id: int,
    conversation_id: Optional[int] = None,
) -> list[StateLog]:
    """Return log entries ordered by applied_at ascending, optionally filtered by conversation_id."""
    query = db.query(StateLog).filter(StateLog.user_id == user_id)
    if conversation_id is not None:
        query = query.filter(StateLog.conversation_id == conversation_id)
    return query.order_by(StateLog.applied_at.asc()).all()

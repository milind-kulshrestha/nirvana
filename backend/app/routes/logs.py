"""Agent log routes — read-only access to ``~/.nirvana/logs/*.jsonl``.

URL surface::

    GET /api/logs                         list conversations with log files
    GET /api/logs/insights                aggregate token/cost/tool analytics
    GET /api/logs/{conversation_id}       return parsed JSONL events
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.agent.turn_logger import list_logged_conversations, read_log
from app.lib.agent.usage_insights import compute_usage_insights
from app.models.conversation import Conversation
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()


def conversation_short_name(conversation_id: int) -> str:
    return f"C{conversation_id}"


@router.get("")
async def list_logs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all conversations that have log files, enriched with titles."""
    logs = list_logged_conversations()

    # Batch-fetch conversation titles scoped to current_user; also excludes
    # orphaned/subagent child logs (900xxx) and other users' logs in multi-user mode.
    cids = [l["conversation_id"] for l in logs]
    if cids:
        convos = (
            db.query(Conversation.id, Conversation.title)
            .filter(Conversation.id.in_(cids), Conversation.user_id == current_user.id)
            .all()
        )
        title_map = {c.id: c.title for c in convos}
    else:
        title_map = {}

    visible = []
    for log in logs:
        cid = log["conversation_id"]
        if cid not in title_map:
            continue
        log["short_name"] = conversation_short_name(cid)
        log["title"] = title_map.get(cid) or f"Conversation {cid}"
        visible.append(log)

    return visible


@router.get("/insights")
async def get_usage_insights(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
):
    """Aggregate token/cost/tool-usage analytics over the last ``days`` days.

    Reads the local turn logs only (no DB), so it works in both run modes.
    """
    return compute_usage_insights(days=days)


@router.get("/{conversation_id}")
async def get_log(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return all log events for a conversation."""
    # Verify ownership
    convo = (
        db.query(Conversation)
        .filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id,
        )
        .first()
    )
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    events = read_log(conversation_id)
    return {
        "conversation_id": conversation_id,
        "short_name": conversation_short_name(conversation_id),
        "title": convo.title,
        "events": events,
    }

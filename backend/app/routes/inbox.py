"""Companion Inbox & Proactive Desk Pulse API.

Single read/write seam for autonomous companion outputs (triggered alerts,
alert investigations, ready daily briefings, workflow completions, and signal
outcome reviews) plus the lightweight ``/api/inbox/pulse`` snapshot powering
the proactive Companion Desk header and navigation unread badge.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.alert import Alert
from app.models.briefing import BriefingRun
from app.models.calendar_event import CalendarEvent
from app.models.inbox_item import InboxItem
from app.models.pending_action import PendingAction
from app.models.portfolio_position import PortfolioPosition
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.routes.auth import get_current_user

router = APIRouter()


class InboxUpdate(BaseModel):
    status: str  # read | unread | dismissed


def _serialize(item: InboxItem) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "symbol": item.symbol,
        "title": item.title,
        "summary": item.summary,
        "status": item.status,
        "alert_id": item.alert_id,
        "conversation_id": item.conversation_id,
        "view_slug": item.view_slug,
        "meta": item.meta_json,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


@router.get("")
def list_inbox(
    status: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(InboxItem).filter(InboxItem.user_id == current_user.id)
    if status:
        q = q.filter(InboxItem.status == status)
    else:
        q = q.filter(InboxItem.status != "dismissed")
    items = q.order_by(InboxItem.created_at.desc(), InboxItem.id.desc()).limit(limit).all()
    unread_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "unread")
        .count()
    )
    return {
        "unread_count": unread_count,
        "items": [_serialize(i) for i in items],
    }


@router.patch("/{item_id}")
def update_inbox_item(
    item_id: int,
    payload: InboxUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.status not in ("unread", "read", "dismissed"):
        raise HTTPException(status_code=422, detail="Invalid status")
    item = (
        db.query(InboxItem)
        .filter(InboxItem.id == item_id, InboxItem.user_id == current_user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Inbox item not found")
    item.status = payload.status
    db.commit()
    db.refresh(item)
    return _serialize(item)


@router.post("/mark-all-read")
def mark_all_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    updated = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "unread")
        .update({"status": "read"}, synchronize_session="fetch")
    )
    db.commit()
    return {"updated": updated}


@router.get("/pulse")
def desk_pulse(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lightweight proactive snapshot for the Companion Desk & TopNav badges."""
    unread_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "unread")
        .count()
    )
    recent_inbox = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status != "dismissed")
        .order_by(InboxItem.created_at.desc(), InboxItem.id.desc())
        .limit(6)
        .all()
    )
    pending_actions_count = (
        db.query(PendingAction)
        .filter(
            PendingAction.user_id == current_user.id,
            PendingAction.status == "pending",
        )
        .count()
    )
    armed_alerts_count = (
        db.query(Alert)
        .filter(Alert.user_id == current_user.id, Alert.status == "armed")
        .count()
    )
    latest_run = (
        db.query(BriefingRun)
        .filter(BriefingRun.user_id == current_user.id)
        .order_by(BriefingRun.run_date.desc(), BriefingRun.id.desc())
        .first()
    )
    latest_briefing = None
    if latest_run:
        latest_briefing = {
            "id": latest_run.id,
            "run_date": latest_run.run_date.isoformat(),
            "status": latest_run.status,
            "completed_at": (
                latest_run.completed_at.isoformat() if latest_run.completed_at else None
            ),
            "view_slug": "daily-briefing",
        }

    # Upcoming 7-day holdings earnings + high-importance macro events
    today = date.today()
    horizon = today + timedelta(days=7)
    wl_syms = {
        r[0].upper()
        for r in db.query(WatchlistItem.symbol)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .filter(Watchlist.user_id == current_user.id)
        .distinct()
        .all()
        if r[0]
    }
    try:
        pf_syms = {
            r[0].upper()
            for r in db.query(PortfolioPosition.symbol).distinct().all()
            if r[0] and "*" not in r[0] and " " not in r[0]
        }
    except Exception:
        pf_syms = set()
    universe = wl_syms | pf_syms

    cal_rows = (
        db.query(CalendarEvent)
        .filter(
            CalendarEvent.event_date >= today,
            CalendarEvent.event_date <= horizon,
        )
        .order_by(CalendarEvent.event_date.asc(), CalendarEvent.id.asc())
        .all()
    )
    upcoming_events = [
        {
            "id": e.id,
            "event_date": e.event_date.isoformat(),
            "event_type": e.event_type,
            "title": e.title,
            "ticker": e.ticker,
            "importance": e.importance,
        }
        for e in cal_rows
        if (e.ticker and e.ticker.upper() in universe)
        or (e.ticker is None and e.importance == "high")
    ][:8]

    # Cached regime (read-only, never blocks on network)
    regime = None
    try:
        from app.lib import market_cache

        cached = market_cache.get_cached_quote(f"__regime__:{current_user.id}")
        if isinstance(cached, dict) and cached.get("regime"):
            regime = {
                "regime": cached.get("regime"),
                "score": cached.get("score"),
                "as_of": cached.get("as_of"),
            }
    except Exception:
        pass

    return {
        "unread_count": unread_count,
        "pending_actions_count": pending_actions_count,
        "armed_alerts_count": armed_alerts_count,
        "latest_briefing": latest_briefing,
        "upcoming_events": upcoming_events,
        "regime": regime,
        "inbox": [_serialize(i) for i in recent_inbox],
    }

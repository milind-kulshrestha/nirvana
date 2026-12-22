"""Companion Inbox & Proactive Desk Pulse API.

Single read/write seam for autonomous companion outputs (triggered alerts,
alert investigations, ready daily briefings, workflow completions, and signal
outcome reviews) plus the lightweight ``/api/inbox/pulse`` snapshot powering
the proactive Companion Desk header and navigation unread badge.
"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.alert import Alert
from app.models.briefing import BriefingRun, Signal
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
    status: str  # unread | read | snoozed | dismissed
    snooze_hours: float | None = None
    snoozed_until: datetime | None = None


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _resurface_expired_snoozes(db: Session, user_id: int) -> int:
    """Wake any snoozed inbox items whose snoozed_until has elapsed."""
    now = _utcnow_naive()
    expired = (
        db.query(InboxItem)
        .filter(
            InboxItem.user_id == user_id,
            InboxItem.status == "snoozed",
            InboxItem.snoozed_until.isnot(None),
            InboxItem.snoozed_until <= now,
        )
        .all()
    )
    if not expired:
        return 0
    for item in expired:
        item.status = "unread"
        item.snoozed_until = None
    db.commit()
    return len(expired)


def _serialize(item: InboxItem) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "symbol": item.symbol,
        "title": item.title,
        "summary": item.summary,
        "status": item.status,
        "snoozed_until": item.snoozed_until.isoformat() if item.snoozed_until else None,
        "alert_id": item.alert_id,
        "conversation_id": item.conversation_id,
        "view_slug": item.view_slug,
        "meta": item.meta_json,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


def _serialize_signal_outcome(sig: Signal) -> dict:
    return {
        "id": sig.id,
        "run_date": sig.run_date.isoformat() if sig.run_date else None,
        "subject": sig.subject,
        "signal_type": sig.signal_type,
        "score": sig.score,
        "recommended_move": sig.recommended_move,
        "evidence": sig.evidence,
        "why_now": sig.why_now,
        "outcome_score": sig.outcome_score,
        "outcome_note": sig.outcome_note,
        "status": "scored" if sig.outcome_score is not None else "pending",
    }


def build_outcomes_summary(db: Session, user_id: int, limit: int = 6) -> dict:
    """Summarize recent symbol-scoped briefing signal outcomes for the Desk."""
    signals = (
        db.query(Signal)
        .filter(
            Signal.user_id == user_id,
            Signal.subject_type == "symbol",
        )
        .order_by(Signal.run_date.desc(), Signal.id.desc())
        .limit(40)
        .all()
    )
    scored = [s for s in signals if s.outcome_score is not None]
    pending = [s for s in signals if s.outcome_score is None]
    scored_count = len(scored)
    pending_count = len(pending)

    if scored_count:
        hits = sum(1 for s in scored if (s.outcome_score or 0) > 0)
        hit_rate_pct = round((hits / scored_count) * 100.0, 1)
        avg_return_pct = round(
            sum(float(s.outcome_score) for s in scored) / scored_count, 2
        )
    else:
        hit_rate_pct = None
        avg_return_pct = None

    # Prefer scored signals first so "did last week's signal play out?" is front and center,
    # then backfill with pending signals so the user sees what is being tracked.
    ordered = scored[:limit] + pending[: max(0, limit - len(scored))]
    return {
        "scored_count": scored_count,
        "pending_count": pending_count,
        "hit_rate_pct": hit_rate_pct,
        "avg_return_pct": avg_return_pct,
        "signals": [_serialize_signal_outcome(s) for s in ordered],
    }


@router.get("")
def list_inbox(
    status: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _resurface_expired_snoozes(db, current_user.id)
    q = db.query(InboxItem).filter(InboxItem.user_id == current_user.id)
    if status:
        q = q.filter(InboxItem.status == status)
    else:
        q = q.filter(InboxItem.status.notin_(("dismissed", "snoozed")))
    items = q.order_by(InboxItem.created_at.desc(), InboxItem.id.desc()).limit(limit).all()
    unread_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "unread")
        .count()
    )
    snoozed_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "snoozed")
        .count()
    )
    return {
        "unread_count": unread_count,
        "snoozed_count": snoozed_count,
        "items": [_serialize(i) for i in items],
    }


@router.patch("/{item_id}")
def update_inbox_item(
    item_id: int,
    payload: InboxUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.status not in ("unread", "read", "snoozed", "dismissed"):
        raise HTTPException(status_code=422, detail="Invalid status")
    item = (
        db.query(InboxItem)
        .filter(InboxItem.id == item_id, InboxItem.user_id == current_user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Inbox item not found")
    item.status = payload.status
    if payload.status == "snoozed":
        if payload.snoozed_until is not None:
            dt = payload.snoozed_until
            if dt.tzinfo is not None:
                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
            item.snoozed_until = dt
        else:
            hours = payload.snooze_hours if payload.snooze_hours and payload.snooze_hours > 0 else 4.0
            item.snoozed_until = _utcnow_naive() + timedelta(hours=hours)
    else:
        item.snoozed_until = None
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
    _resurface_expired_snoozes(db, current_user.id)
    unread_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "unread")
        .count()
    )
    snoozed_count = (
        db.query(InboxItem)
        .filter(InboxItem.user_id == current_user.id, InboxItem.status == "snoozed")
        .count()
    )
    recent_inbox = (
        db.query(InboxItem)
        .filter(
            InboxItem.user_id == current_user.id,
            InboxItem.status.notin_(("dismissed", "snoozed")),
        )
        .order_by(InboxItem.created_at.desc(), InboxItem.id.desc())
        .limit(8)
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
        "snoozed_count": snoozed_count,
        "pending_actions_count": pending_actions_count,
        "armed_alerts_count": armed_alerts_count,
        "latest_briefing": latest_briefing,
        "upcoming_events": upcoming_events,
        "regime": regime,
        "inbox": [_serialize(i) for i in recent_inbox],
        "outcomes": build_outcomes_summary(db, current_user.id),
    }

"""Briefing REST API (issue #98) — run status + manual trigger.

Thin layer like the alerts routes: auth via ``get_current_user``, no permission
pipeline (that governs agent tools, not direct dashboard actions). ``POST /run``
is the dev/manual trigger and the future "Run now" button; the run itself
executes in a thread because ``run_daily_briefing`` is sync and owns a session.
"""

import logging
import threading

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.briefing import BriefingRun, Signal
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/latest")
def get_latest_run(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The most recent briefing run for the polling notification hook."""
    run = (
        db.query(BriefingRun)
        .filter(BriefingRun.user_id == current_user.id)
        .order_by(BriefingRun.run_date.desc(), BriefingRun.id.desc())
        .first()
    )
    if not run:
        return {"run_date": None, "status": None}
    return {
        "run_date": run.run_date.isoformat(),
        "status": run.status,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "view_slug": run.view_slug,
        "news_count": run.news_count,
        "signal_count": run.signal_count,
        "shortlist_count": run.shortlist_count,
        "error": run.error,
    }


@router.post("/run")
def trigger_run(
    force: bool = False,
    current_user: User = Depends(get_current_user),
):
    """Kick a briefing run in a background thread; returns immediately."""
    from app.lib.briefing.runner import run_daily_briefing

    def _run():
        try:
            run_daily_briefing(force=force)
        except Exception:
            logger.exception("briefing: manual run failed")

    threading.Thread(target=_run, name="briefing-manual-run", daemon=True).start()
    return {"status": "started", "force": force}


@router.get("/outcomes")
def list_signal_outcomes(
    status: str | None = Query(default=None),  # scored | pending
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return historical briefing signal outcomes ("did last week's signal play out?")."""
    from app.routes.inbox import build_outcomes_summary, _serialize_signal_outcome

    summary = build_outcomes_summary(db, current_user.id, limit=limit)
    if status in ("scored", "pending"):
        q = db.query(Signal).filter(
            Signal.user_id == current_user.id,
            Signal.subject_type == "symbol",
        )
        if status == "scored":
            q = q.filter(Signal.outcome_score.isnot(None))
        else:
            q = q.filter(Signal.outcome_score.is_(None))
        rows = q.order_by(Signal.run_date.desc(), Signal.id.desc()).limit(limit).all()
        summary["signals"] = [_serialize_signal_outcome(s) for s in rows]
    return summary


@router.post("/outcomes/evaluate")
def run_outcomes_now(
    lookback_days: int = Query(default=7, ge=1, le=60),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Score any mature unscored signals immediately and return updated outcomes."""
    from app.lib.briefing.outcomes import evaluate_signal_outcomes
    from app.routes.inbox import build_outcomes_summary

    stats = evaluate_signal_outcomes(db, lookback_days=lookback_days)
    return {
        "stats": stats,
        "outcomes": build_outcomes_summary(db, current_user.id),
    }

"""Briefing REST API (issue #98) — run status + manual trigger.

Thin layer like the alerts routes: auth via ``get_current_user``, no permission
pipeline (that governs agent tools, not direct dashboard actions). ``POST /run``
is the dev/manual trigger and the future "Run now" button; the run itself
executes in a thread because ``run_daily_briefing`` is sync and owns a session.
"""

import logging
import threading

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.briefing import BriefingRun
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

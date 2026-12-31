"""Daily briefing runner — a headless agent turn on the existing harness (issue #98).

APScheduler (or ``POST /api/briefing/run``) calls :func:`run_daily_briefing`,
which stages the day's news, creates a real Conversation (so the run shows up
in the Logs page), drives one ``InvestmentAgent`` turn under a locked-down
permission config, and verifies the ``daily-briefing`` view was actually
saved before marking the run completed.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
from app.lib.agent.harness import InvestmentAgent
from app.lib.agent.tool_protocol import MutationTrigger

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")
VIEW_SLUG = "daily-briefing"
AGENT_SLUG = "daily-briefing"
TURN_TIMEOUT_SECONDS = 600
_BRIEFING_RUN_LOCK = threading.Lock()

# Headless Ask never blocks — it creates a PendingAction and the turn moves on,
# i.e. an un-allowed save would silently never persist. The allow-list is
# mandatory, not defensive. Deny beats allow, so the user's own deny rules and
# this lockdown both survive the merge. save_view folded into the workspace
# composite (#223), so the composite itself is allowed here.
RUN_ALLOW = (
    "workspace",
    "record_signals",
    "get_news_items",
    "get_signal_history",
    "get_market_internals",
    "get_signal_convergence",
)
REGIME_SUBJECT = "__regime__"
RUN_DENY = (
    "execute_python",
    "run_script",
    "save_script",
    "export_report",
    "propose_action",
    "workspace:delete",
    "workspace:run",
)


def _merged_permissions() -> dict:
    """User's config permissions + the briefing run's allow/deny lockdown."""
    try:
        from app.lib.config_manager import config_manager

        user_perms = (config_manager.get_all() or {}).get("permissions", {})
    except Exception:
        user_perms = {}
    return {
        "permissions": {
            "allow": sorted(set(user_perms.get("allow", [])) | set(RUN_ALLOW)),
            "deny": sorted(set(user_perms.get("deny", [])) | set(RUN_DENY)),
        }
    }


def _harness_config():
    from dataclasses import replace

    return replace(
        DEFAULT_HARNESS_CONFIG,
        permissions_config=_merged_permissions(),
        max_iterations=20,
        session_memory_enabled=False,
    )


def _resolve_local_user(db):
    """Mirror routes/auth.py single-user resolution (local@nirvana.app)."""
    from app.models.user import User

    user = db.query(User).filter(User.email == "local@nirvana.app").first()
    if not user:
        user = User(email="local@nirvana.app", password_hash="single-user-mode")
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def _view_saved_fresh(view_slug: str, since: datetime) -> bool:
    """Did the agent actually save the view during this run? (mtime check)"""
    from app.lib.files.base import slug_path

    try:
        path = slug_path("views", view_slug)
        if not path.exists():
            return False
        mtime = datetime.utcfromtimestamp(path.stat().st_mtime)
        return mtime >= since - timedelta(seconds=5)
    except Exception:
        return False


def _default_fetch():
    """SENSE staging default: fetch every configured feed."""
    from app.lib.briefing.feeds import fetch_all_feeds, load_feeds_config

    return fetch_all_feeds(load_feeds_config())


def _default_regime(db, user_id: int) -> dict:
    from app.lib.market_internals import regime_for_user

    return regime_for_user(db, user_id)


def _record_regime(db, run, user_id: int, regime) -> None:
    """One __regime__ Signal per run — regime history on the signals table."""
    import json

    from app.models.briefing import Signal

    try:
        result = regime(db, user_id)
    except Exception:
        logger.warning("briefing: regime composite failed", exc_info=True)
        return
    db.add(
        Signal(
            user_id=user_id,
            run_id=run.id,
            run_date=run.run_date,
            subject=REGIME_SUBJECT,
            subject_type="theme",
            signal_type="regime",
            evidence=json.dumps(result),
            score=result.get("score"),
            included_in_briefing=False,
        )
    )
    db.commit()


async def _run_agent_turn(
    db,
    user_id: int,
    conversation_id: int,
    prompt: str,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> dict:
    """One headless turn. Returns {'content': str, 'error': str | None}."""
    agent = InvestmentAgent(
        user_id=user_id,
        db=db,
        conversation_id=conversation_id,
        config=_harness_config(),
        trigger=trigger,
    )
    final = {"content": "", "error": None}
    async for event in agent.stream_response([{"role": "user", "content": prompt}]):
        ev_type = event["type"]
        if ev_type == "done":
            final["content"] = event.get("content", "")
        elif ev_type == "error":
            final["error"] = event.get("message", "unknown agent error")
        elif ev_type in ("incomplete", "malformed"):
            final["error"] = (
                event.get("message")
                or f"agent turn {ev_type}: {event.get('reason', 'unknown')}"
            )
        elif ev_type == "waiting_for_action":
            final["error"] = (
                f"headless run blocked waiting for confirmation "
                f"(action_id={event.get('action_id')})"
            )
    return final


def run_daily_briefing(
    run_date: date | None = None,
    *,
    force: bool = False,
    db=None,
    fetch=None,
    regime=None,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> dict:
    """Run the daily briefing pipeline for one (user, day). Sync; owns its session.

    Returns ``{"run_id": int | None, "status": str, "error": str | None}``.
    """
    from app.models.briefing import BriefingRun, NewsItem, Signal
    from app.models.conversation import Conversation
    from app.models.message import Message

    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()
    try:
        run_date = run_date or datetime.now(ET).date()
        user = _resolve_local_user(db)

        existing = (
            db.query(BriefingRun)
            .filter(BriefingRun.user_id == user.id, BriefingRun.run_date == run_date)
            .first()
        )
        if existing and not force:
            logger.info("briefing: run for %s already exists — skipping", run_date)
            return {"run_id": existing.id, "status": "skipped", "error": None}

        if existing:
            # Forced re-run supersedes the day's record: reuse the row (the
            # unique guard forbids a second one) and replace its signals so
            # signal history doesn't double-count the day.
            db.query(Signal).filter(Signal.run_id == existing.id).delete()
            run = existing
            run.status = "running"
            run.started_at = datetime.utcnow()
            run.completed_at = None
            run.error = None
            db.commit()
        else:
            run = BriefingRun(user_id=user.id, run_date=run_date, status="running")
            db.add(run)
            try:
                db.commit()
            except Exception:
                db.rollback()
                logger.info("briefing: lost the run lock for %s — skipping", run_date)
                return {"run_id": None, "status": "skipped", "error": None}
        db.refresh(run)

        # SENSE staging — a dead network is a quiet day, not a failed run.
        try:
            from app.lib.briefing.feeds import stage_news_items

            items = (fetch or _default_fetch)()
            run.news_count = stage_news_items(db, items, user_id=user.id)
        except Exception:
            logger.warning("briefing: feed staging failed", exc_info=True)
            run.news_count = 0

        _record_regime(db, run, user.id, regime or _default_regime)

        conversation = Conversation(
            user_id=user.id,
            title=f"Daily Briefing — {run_date.isoformat()}",
            agent_slug=AGENT_SLUG,
            skill_slugs=["view-authoring"],
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        run.conversation_id = conversation.id

        prompt = (
            f"Generate today's daily briefing for {run_date.strftime('%A, %B %d, %Y')}. "
            "Follow your pipeline contract: SENSE, SCORE, history, WRITE, CHECK, "
            f"LOG with record_signals, then save it with workspace (operation "
            f"'save') at slug '{VIEW_SLUG}'. "
            "Important view schema: schema_version=1, title, and blocks where EVERY "
            "block uses 'kind' (never 'type') from ONLY: 'markdown' ({kind, content}), "
            "'metric_grid' ({kind, items}), 'table' ({kind, columns, rows}), 'chart', "
            "or 'quote_card'."
        )
        db.add(Message(conversation_id=conversation.id, role="user", content=prompt))
        db.commit()

        try:
            final = asyncio.run(
                asyncio.wait_for(
                    _run_agent_turn(
                        db, user.id, conversation.id, prompt, trigger
                    ),
                    timeout=TURN_TIMEOUT_SECONDS,
                )
            )
        except asyncio.TimeoutError:
            final = {
                "content": "",
                "error": f"agent turn timed out after {TURN_TIMEOUT_SECONDS}s",
            }
        except Exception as e:
            final = {"content": "", "error": f"agent turn crashed: {e}"}

        if final.get("content"):
            db.add(
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=final["content"],
                )
            )

        signal_rows = db.query(Signal).filter(
            Signal.run_id == run.id, Signal.subject != REGIME_SUBJECT
        )
        run.signal_count = signal_rows.count()
        run.shortlist_count = signal_rows.filter(
            Signal.included_in_briefing.is_(True)
        ).count()

        if final.get("error"):
            run.status = "failed"
            run.error = final["error"]
        elif not _view_saved_fresh(VIEW_SLUG, run.started_at):
            run.status = "failed"
            run.error = f"agent turn finished but view '{VIEW_SLUG}' was not saved"
        else:
            run.status = "completed"
            if run.signal_count == 0:
                logger.warning("briefing: view saved with 0 recorded signals")
            try:
                from app.models.inbox_item import InboxItem

                db.add(
                    InboxItem(
                        user_id=user.id,
                        kind="briefing_ready",
                        title=f"Daily Briefing Ready — {run_date.strftime('%b %d')}",
                        summary=(
                            f"{run.shortlist_count or 0} shortlisted signal(s) from "
                            f"{run.news_count or 0} staged news items."
                        ),
                        status="unread",
                        conversation_id=conversation.id,
                        view_slug=VIEW_SLUG,
                        meta_json={
                            "run_id": run.id,
                            "run_date": run_date.isoformat(),
                            "signal_count": run.signal_count,
                            "shortlist_count": run.shortlist_count,
                        },
                    )
                )
            except Exception:
                logger.debug("briefing: failed to record inbox item", exc_info=True)
        run.completed_at = datetime.utcnow()
        db.commit()
        logger.info(
            "briefing: run %s for %s — %s (news=%s signals=%s shortlist=%s)",
            run.id,
            run_date,
            run.status,
            run.news_count,
            run.signal_count,
            run.shortlist_count,
        )
        return {"run_id": run.id, "status": run.status, "error": run.error}
    finally:
        if owns_session:
            db.close()


def has_completed_run_today() -> bool:
    """Startup catch-up guard: any completed run for today (ET)?"""
    from app.database import SessionLocal
    from app.models.briefing import BriefingRun

    db = SessionLocal()
    try:
        return (
            db.query(BriefingRun)
            .filter(
                BriefingRun.run_date == datetime.now(ET).date(),
                BriefingRun.status == "completed",
            )
            .first()
            is not None
        )
    finally:
        db.close()


def run_daily_briefing_job() -> None:
    """Scheduler shim — swallow everything so the scheduler thread survives."""
    try:
        run_daily_briefing(trigger=MutationTrigger.APPROVED_SCHEDULE)
    except Exception:
        logger.exception("briefing: scheduled run failed")

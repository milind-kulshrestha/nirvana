"""
Background scheduler for market data refresh.

Uses APScheduler's BackgroundScheduler to periodically fetch and cache market
data so that user-facing requests can be served from DuckDB instead of hitting
the API every time.

The BackgroundScheduler runs jobs in a thread pool, keeping uvicorn's async
event loop free to handle HTTP requests.

Jobs:
  1. refresh_quotes  - every 15 min during market hours (9:30-16:00 ET, weekdays)
  2. daily_snapshot  - 6:00 PM ET on weekdays (end-of-day prices)
"""

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.lib.agent.tool_protocol import MutationTrigger

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_tradeable_symbol(symbol: str | None) -> bool:
    """Exclude cash/brokerage placeholders like ``SPAXX**`` or ``Pending Activity``."""
    if not symbol:
        return False
    s = symbol.strip()
    return bool(s) and "*" not in s and " " not in s


def _get_all_tracked_symbols() -> list[str]:
    """Query the app database for every unique tradeable symbol across
    watchlists AND portfolio positions (the unified investment universe)."""
    from app.database import SessionLocal
    from app.models.portfolio_position import PortfolioPosition
    from app.models.watchlist_item import WatchlistItem

    db = SessionLocal()
    try:
        wl_rows = db.query(WatchlistItem.symbol).distinct().all()
        symbols = {row[0].upper() for row in wl_rows if _is_tradeable_symbol(row[0])}
        try:
            pf_rows = db.query(PortfolioPosition.symbol).distinct().all()
            symbols.update(
                row[0].upper() for row in pf_rows if _is_tradeable_symbol(row[0])
            )
        except Exception:
            pass  # Graceful fallback if table absent in minimal test DB
        return sorted(symbols)
    finally:
        db.close()


def _get_all_watchlist_symbols() -> list[str]:
    """Back-compat alias returning the unified tracked universe (watchlists + portfolio)."""
    return _get_all_tracked_symbols()


# ---------------------------------------------------------------------------
# Job 1: Refresh quotes (every 15 min during market hours)
# ---------------------------------------------------------------------------


def refresh_quotes() -> None:
    """Fetch fresh quotes for every watchlist symbol and cache them."""
    try:
        symbols = _get_all_watchlist_symbols()
        if not symbols:
            return

        logger.info("Scheduler: refreshing quotes for %d symbols", len(symbols))

        from app.lib import market_data

        for symbol in symbols:
            try:
                env = market_data.get_quote(symbol)
                if env["data"] is None:
                    logger.warning(
                        "Scheduler: quote refresh returned no data for %s (%s)",
                        symbol,
                        env["meta"].get("error_class"),
                    )
            except Exception:
                logger.warning("Scheduler: failed to refresh quote for %s", symbol)
    except Exception:
        logger.exception("Scheduler: refresh_quotes job failed")


# ---------------------------------------------------------------------------
# Job 2: Daily snapshot (6 PM ET on weekdays)
# ---------------------------------------------------------------------------


def daily_snapshot() -> None:
    """Fetch EOD prices for all watchlist symbols, cache them, and materialize
    one typed stock_metrics row per symbol (#191).

    get_history warms daily_prices; get_performance/get_technicals then read from
    that warm cache (or their own TTL cache) — reused, not recomputed — and are
    flattened into the typed table for cross-sectional rank + screen. A provider
    failure on one symbol skips its row and continues.
    """
    try:
        symbols = _get_all_watchlist_symbols()
        if not symbols:
            return

        logger.info("Scheduler: daily snapshot for %d symbols", len(symbols))

        from app.lib import market_cache, market_data

        today = _today_et()
        built_at = datetime.now(timezone.utc).replace(tzinfo=None)

        for symbol in symbols:
            try:
                env = market_data.get_history(symbol, months=12)
                if env["data"] is None:
                    logger.warning(
                        "Scheduler: daily snapshot returned no data for %s (%s)",
                        symbol,
                        env["meta"].get("error_class"),
                    )

                perf = market_data.get_performance(symbol)["data"]
                tech = market_data.get_technicals(symbol)["data"]
                if perf is None and tech is None:
                    continue
                market_cache.upsert_stock_metrics(
                    symbol, today, perf or {}, tech or {}, built_at
                )
            except Exception:
                logger.warning("Scheduler: failed daily snapshot for %s", symbol)
    except Exception:
        logger.exception("Scheduler: daily_snapshot job failed")


# ---------------------------------------------------------------------------
# Job 3: Calendar refresh (5 AM ET daily)
# ---------------------------------------------------------------------------


def refresh_calendar() -> None:
    """Refresh the macro/earnings/corporate-events calendar cache.

    Runs in the scheduler's thread pool, so the synchronous fetch loop never
    blocks uvicorn's event loop. All failures are swallowed — a flaky upstream
    can't crash the scheduler thread.
    """
    try:
        from app.lib import calendar_service

        stats = calendar_service.refresh_calendar_cache()
        logger.info(
            "Scheduler: calendar refresh — %d inserted, %d updated",
            stats.get("inserted", 0),
            stats.get("updated", 0),
        )
    except Exception:
        logger.exception("Scheduler: refresh_calendar job failed")


# ---------------------------------------------------------------------------
# Job 4: Alert evaluation (every 15 min during market hours)
# ---------------------------------------------------------------------------


def evaluate_alerts_job() -> None:
    """Evaluate armed price alerts against live market data.

    Thin scheduler shim around ``alerts.evaluation.run_alert_evaluation`` (which
    owns the DB session + envelope fetching and swallows its own errors). Wrapped
    again here so a registry-import failure can't crash the scheduler thread.
    """
    try:
        from app.lib.alerts import evaluation

        evaluation.run_alert_evaluation()
    except Exception:
        logger.exception("Scheduler: evaluate_alerts_job failed")


def evaluate_news_alerts_job() -> None:
    """Evaluate armed breaking-news alerts 24/7 (after hours and weekends)."""
    try:
        from app.lib.alerts import evaluation

        evaluation.run_alert_evaluation(only_news=True)
    except Exception:
        logger.exception("Scheduler: evaluate_news_alerts_job failed")


def evaluate_signal_outcomes_job() -> None:
    """Weekly outcome review: score mature briefing signals against realized prices."""
    try:
        from app.lib.briefing import outcomes

        outcomes.run_signal_outcome_job()
    except Exception:
        logger.exception("Scheduler: evaluate_signal_outcomes_job failed")


def refresh_news_job() -> None:
    """Hourly RSS feed fetch + holdings symbol linking for Market Radar."""
    try:
        from app.database import SessionLocal
        from app.lib.briefing.feeds import refresh_news_feeds
        from app.lib.briefing.runner import _resolve_local_user

        db = SessionLocal()
        try:
            user = _resolve_local_user(db)
            inserted = refresh_news_feeds(db, user.id)
            if inserted:
                logger.info("Scheduler: staged %d new RSS headline(s)", inserted)
        finally:
            db.close()
    except Exception:
        logger.exception("Scheduler: refresh_news_job failed")


# ---------------------------------------------------------------------------
# Job 5: Scheduled script runs (issue #91)
# ---------------------------------------------------------------------------


def run_scheduled_scripts_job() -> None:
    """Run every persistent script whose interval schedule is due.

    Thin scheduler shim around ``scripts.run_due_scripts`` (which stamps each
    run's freshness marker and swallows per-script errors). Wrapped again here
    so an import failure can't crash the scheduler thread.
    """
    try:
        from app.lib.agent import scripts

        ran = scripts.run_due_scripts()
        if ran:
            logger.info("Scheduler: ran %d scheduled script(s): %s", len(ran), ran)
    except Exception:
        logger.exception("Scheduler: run_scheduled_scripts_job failed")


# ---------------------------------------------------------------------------
# Job 6: Daily briefing (6:45 AM ET weekdays, issue #98)
# ---------------------------------------------------------------------------


def run_daily_briefing_job() -> None:
    """Generate the morning briefing via a headless agent run.

    Thin scheduler shim around ``briefing.runner.run_daily_briefing_job`` (which
    owns the DB session, the double-run guard, and swallows its own errors).
    Wrapped again here so an import failure can't crash the scheduler thread.
    """
    try:
        from app.lib.briefing import runner

        runner.run_daily_briefing_job()
    except Exception:
        logger.exception("Scheduler: run_daily_briefing_job failed")


# ---------------------------------------------------------------------------
# Job 7: Post-earnings summaries (10 PM ET weekdays, issue #156)
# ---------------------------------------------------------------------------


def _today_et() -> datetime.date:
    """Today's date in market (ET) time — wrapped so tests can pin it."""
    return datetime.now(ET).date()


def _earnings_symbols_today() -> list[str]:
    """Distinct tickers with an ``earnings`` calendar event dated today (ET)."""
    from app.database import SessionLocal
    from app.models.calendar_event import CalendarEvent

    today = _today_et()
    db = SessionLocal()
    try:
        rows = (
            db.query(CalendarEvent.ticker)
            .filter(
                CalendarEvent.event_type == "earnings",
                CalendarEvent.event_date == today,
                CalendarEvent.ticker.isnot(None),
            )
            .distinct()
            .all()
        )
        return [row[0].upper() for row in rows if row[0]]
    finally:
        db.close()


def run_earnings_summaries_job() -> None:
    """Fire one headless earnings-summary run per symbol that reported today.

    No-op when the calendar returns no earnings. Each run saves a
    ``earnings-{SYMBOL}-{DATE}`` view (auto-discoverable in the sidebar). Errors
    are swallowed per-symbol and again around the whole job so one bad run — or
    an import failure — can't crash the scheduler thread.
    """
    try:
        symbols = _earnings_symbols_today()
        if not symbols:
            return

        from app.lib import views_runner

        event_date = _today_et()
        logger.info("Scheduler: earnings summaries for %d symbol(s)", len(symbols))
        for symbol in symbols:
            try:
                views_runner.run_earnings_summary(
                    symbol,
                    event_date,
                    trigger=MutationTrigger.APPROVED_SCHEDULE,
                )
            except Exception:
                logger.exception("Scheduler: earnings summary failed for %s", symbol)
    except Exception:
        logger.exception("Scheduler: run_earnings_summaries_job failed")


def schedule_briefing_catchup() -> None:
    """One-shot catch-up for sleeping laptops (issue #98).

    If it's a weekday between 6:45 AM and 4 PM ET and no briefing completed
    today, schedule a run 30 seconds from now.
    """
    try:
        now = datetime.now(ET)
        if now.weekday() >= 5:
            return
        if now < now.replace(hour=6, minute=45, second=0, microsecond=0):
            return
        if now.hour >= 16:
            return

        from app.lib.briefing import runner

        if runner.has_completed_run_today():
            return
        scheduler.add_job(
            run_daily_briefing_job,
            "date",
            run_date=now + timedelta(seconds=30),
            id="daily_briefing_catchup",
            name="Daily briefing catch-up",
            replace_existing=True,
        )
        logger.info("Scheduler: daily briefing catch-up scheduled")
    except Exception:
        logger.exception("Scheduler: schedule_briefing_catchup failed")


# ---------------------------------------------------------------------------
# Job 8: Typed workflow schedules — recurring + event triggers (issue #176)
# ---------------------------------------------------------------------------
#
# Each view carries a typed-union ``schedule`` (see app/lib/files/views.py).
# Recurring views each get their own ``CronTrigger`` (synced on save/delete);
# event views fire from a twice-daily calendar sweep (evening + next morning).
# The schedule vocabulary lives in views.py — no schedule literals here.

_VIEW_JOB_PREFIX = "view_workflow:"


def _recurring_view_job_id(slug: str) -> str:
    return f"{_VIEW_JOB_PREFIX}{slug}"


def run_view_workflow_job(slug: str) -> None:
    """Fire one view's headless workflow run; swallow errors so a crashing
    agent turn can't take down the scheduler thread."""
    try:
        from app.lib import views_runner

        views_runner.run_view_workflow(
            slug, trigger=MutationTrigger.APPROVED_SCHEDULE
        )
    except Exception:
        logger.exception("Scheduler: view workflow '%s' failed", slug)


def sync_view_schedules() -> None:
    """Register one ``CronTrigger`` per recurring-scheduled view and prune the
    rest. Idempotent — safe to call at startup and after every view save/delete
    (wired via the ``views`` cache invalidator). Event views are handled by the
    daily sweep, not here.
    """
    try:
        from app.lib.files import views as views_lib

        desired: dict[str, tuple[str, dict]] = {}
        for v in views_lib.list_views():
            schedule = (v.workflow or {}).get("schedule")
            if (
                isinstance(schedule, dict)
                and schedule.get("type") == views_lib.SCHEDULE_TYPE_RECURRING
            ):
                desired[_recurring_view_job_id(v.slug)] = (
                    v.slug,
                    views_lib.recurring_cron_kwargs(schedule),
                )

        for job in scheduler.get_jobs():
            if job.id.startswith(_VIEW_JOB_PREFIX) and job.id not in desired:
                scheduler.remove_job(job.id)

        for job_id, (slug, cron_kwargs) in desired.items():
            scheduler.add_job(
                run_view_workflow_job,
                CronTrigger(timezone=ET, **cron_kwargs),
                args=[slug],
                id=job_id,
                name=f"View workflow: {slug}",
                replace_existing=True,
                misfire_grace_time=3 * 3600,
                coalesce=True,
            )
    except Exception:
        logger.exception("Scheduler: sync_view_schedules failed")


def _tickers_with_event_on(event_type: str, on_date) -> set[str]:
    """Distinct upper-cased tickers with an *event_type* event dated *on_date*."""
    from app.database import SessionLocal
    from app.models.calendar_event import CalendarEvent

    db = SessionLocal()
    try:
        rows = (
            db.query(CalendarEvent.ticker)
            .filter(
                CalendarEvent.event_type == event_type,
                CalendarEvent.event_date == on_date,
                CalendarEvent.ticker.isnot(None),
            )
            .distinct()
            .all()
        )
        return {row[0].upper() for row in rows if row[0]}
    finally:
        db.close()


def run_event_view_workflows_job(when: str, *, day_offset: int = 0) -> None:
    """Run event-triggered views whose offset matches *when*, when any of the
    view's own subjects has an ``on``-matching CalendarEvent on the target date.

    *day_offset* is subtracted from today: 0 for the same-day evening sweep, 1
    for the next-morning sweep (which fires on events from the prior day). A view
    with multiple subjects fires once if any subject matches. Errors are swallowed
    per-view and around the job so one bad run can't crash the scheduler thread.

    ponytail: next_morning looks back exactly one calendar day, so a Friday
    after-close event won't fire the following Monday. Widen to "prior trading
    day" if Friday-close event schedules become common.
    """
    try:
        from app.lib.files import views as views_lib

        due = [v for v in views_lib.list_views() if _is_event_view(v, when)]
        if not due:
            return

        today = _today_et()
        if day_offset == 1 and today.weekday() == 0:
            # Monday morning sweep looks back to Friday's post-close events.
            on_date = today - timedelta(days=3)
        else:
            on_date = today - timedelta(days=day_offset)
        from app.lib import views_runner

        tickers_by_type: dict[str, set[str]] = {}
        for view in due:
            event_type = view.workflow["schedule"]["on"]
            tickers = tickers_by_type.get(event_type)
            if tickers is None:
                tickers = tickers_by_type[event_type] = _tickers_with_event_on(
                    event_type, on_date
                )
            subjects = {s.upper() for s in (view.subjects or [])}
            if not subjects & tickers:
                continue
            try:
                views_runner.run_view_workflow(
                    view.slug, trigger=MutationTrigger.APPROVED_SCHEDULE
                )
            except Exception:
                logger.exception("Scheduler: event view '%s' failed", view.slug)
    except Exception:
        logger.exception("Scheduler: run_event_view_workflows_job failed")


def _is_event_view(view, when: str) -> bool:
    from app.lib.files import views as views_lib

    schedule = (view.workflow or {}).get("schedule")
    return (
        isinstance(schedule, dict)
        and schedule.get("type") == views_lib.SCHEDULE_TYPE_EVENT
        and schedule.get("when") == when
    )


# ---------------------------------------------------------------------------
# Scheduler instance
# ---------------------------------------------------------------------------

scheduler = BackgroundScheduler(timezone=ET)

# Job 1: every 15 minutes, Mon-Fri, 9:30 AM - 3:45 PM ET
# (last run at 3:45 so data is fresh through close at 4:00)
scheduler.add_job(
    refresh_quotes,
    CronTrigger(
        day_of_week="mon-fri",
        hour="9-15",
        minute="0,15,30,45",
        timezone=ET,
    ),
    id="refresh_quotes",
    name="Refresh watchlist quotes",
    replace_existing=True,
)

# Job 2: 6:00 PM ET, Mon-Fri
scheduler.add_job(
    daily_snapshot,
    CronTrigger(
        day_of_week="mon-fri",
        hour=18,
        minute=0,
        timezone=ET,
    ),
    id="daily_snapshot",
    name="End-of-day price snapshot",
    replace_existing=True,
)

# Job 3: 5:00 AM ET, daily — refresh the calendar before market open.
scheduler.add_job(
    refresh_calendar,
    CronTrigger(
        hour=5,
        minute=0,
        timezone=ET,
    ),
    id="refresh_calendar",
    name="Refresh macro/earnings/corporate-events calendar",
    replace_existing=True,
)

# Job 4: every 15 minutes, Mon-Fri during market hours — evaluate price alerts.
# Aligned with refresh_quotes so alerts read freshly-cached prices each tick.
scheduler.add_job(
    evaluate_alerts_job,
    CronTrigger(
        day_of_week="mon-fri",
        hour="9-15",
        minute="0,15,30,45",
        timezone=ET,
    ),
    id="evaluate_alerts",
    name="Evaluate armed price alerts",
    replace_existing=True,
)

# Job 4b: every 15 minutes 24/7 — breaking-news alerts stay live after hours & weekends.
scheduler.add_job(
    evaluate_news_alerts_job,
    CronTrigger(
        minute="5,20,35,50",
        timezone=ET,
    ),
    id="evaluate_news_alerts",
    name="Evaluate breaking-news alerts (24/7)",
    replace_existing=True,
)

# Job 4c: Fridays 6:30 PM ET — score mature briefing signals against realized prices.
scheduler.add_job(
    evaluate_signal_outcomes_job,
    CronTrigger(
        day_of_week="fri",
        hour=18,
        minute=30,
        timezone=ET,
    ),
    id="evaluate_signal_outcomes",
    name="Evaluate briefing signal outcomes",
    replace_existing=True,
)

# Job 4d: hourly 24/7 — keep RSS feeds + holdings symbol links fresh for Market Radar.
scheduler.add_job(
    refresh_news_job,
    CronTrigger(
        minute=10,
        timezone=ET,
    ),
    id="refresh_news_feeds",
    name="Refresh RSS news feeds and holdings links",
    replace_existing=True,
)

# Job 5: every 5 minutes — run any persistent script whose interval is due.
# The job is cheap when nothing is due (a manifest scan), and each script's
# own interval gates whether it actually runs.
scheduler.add_job(
    run_scheduled_scripts_job,
    CronTrigger(
        minute="*/5",
        timezone=ET,
    ),
    id="run_scheduled_scripts",
    name="Run due persistent scripts",
    replace_existing=True,
)

# Job 6: 6:45 AM ET, Mon-Fri — the daily briefing, after the 5 AM calendar
# refresh and before the open. Generous misfire grace + coalesce so a laptop
# waking mid-morning still gets exactly one briefing.
scheduler.add_job(
    run_daily_briefing_job,
    CronTrigger(
        day_of_week="mon-fri",
        hour=6,
        minute=45,
        timezone=ET,
    ),
    id="daily_briefing",
    name="Daily market intelligence briefing",
    replace_existing=True,
    misfire_grace_time=3 * 3600,
    coalesce=True,
)

# Job 8a/8b: event-triggered view workflows (issue #176). Two daily sweeps off
# each event view's own subjects × CalendarEvent. The evening sweep (10 PM ET,
# post-close like the earnings-summary job) fires same_day_evening views on
# today's events; the morning sweep (8 AM ET, after the 5 AM calendar refresh,
# pre-open) fires next_morning views on the prior day's events. Recurring views
# get their own per-view CronTriggers via sync_view_schedules() (below).
from app.lib.files.views import (  # noqa: E402  (constants, not literals)
    SCHEDULE_EVENT_OFFSETS as _EVENT_OFFSETS,
)

_WHEN_SAME_DAY_EVENING, _WHEN_NEXT_MORNING = _EVENT_OFFSETS

scheduler.add_job(
    run_event_view_workflows_job,
    CronTrigger(day_of_week="mon-fri", hour=22, minute=0, timezone=ET),
    args=[_WHEN_SAME_DAY_EVENING],
    kwargs={"day_offset": 0},
    id="event_views_evening",
    name="Event-triggered views (same-day evening)",
    replace_existing=True,
    misfire_grace_time=3 * 3600,
    coalesce=True,
)

scheduler.add_job(
    run_event_view_workflows_job,
    CronTrigger(day_of_week="mon-fri", hour=8, minute=0, timezone=ET),
    args=[_WHEN_NEXT_MORNING],
    kwargs={"day_offset": 1},
    id="event_views_morning",
    name="Event-triggered views (next morning)",
    replace_existing=True,
    misfire_grace_time=3 * 3600,
    coalesce=True,
)

# Keep the per-view recurring CronTriggers in sync with what's on disk: once at
# import (covers cold start) and after every view save/delete via the ``views``
# cache invalidator, so an edited schedule takes effect without a restart.
from app.lib.files.base import register_cache_invalidator  # noqa: E402

register_cache_invalidator("views", lambda _slug: sync_view_schedules())
sync_view_schedules()

# Job 9: 10:00 PM ET, Mon-Fri — post-earnings summaries. Runs well after the
# 4 PM close and the after-hours calls, so transcripts/reactions are available.
scheduler.add_job(
    run_earnings_summaries_job,
    CronTrigger(
        day_of_week="mon-fri",
        hour=22,
        minute=0,
        timezone=ET,
    ),
    id="earnings_summary",
    name="Post-earnings summaries",
    replace_existing=True,
)

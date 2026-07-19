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
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_all_watchlist_symbols() -> list[str]:
    """Query the app database for every unique symbol across all watchlists."""
    from app.database import SessionLocal
    from app.models.watchlist_item import WatchlistItem

    db = SessionLocal()
    try:
        rows = db.query(WatchlistItem.symbol).distinct().all()
        return [row[0].upper() for row in rows]
    finally:
        db.close()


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
    """Fetch end-of-day prices for all watchlist symbols and cache them."""
    try:
        symbols = _get_all_watchlist_symbols()
        if not symbols:
            return

        logger.info("Scheduler: daily snapshot for %d symbols", len(symbols))

        from app.lib import market_data

        for symbol in symbols:
            try:
                env = market_data.get_history(symbol, months=12)
                if env["data"] is None:
                    logger.warning(
                        "Scheduler: daily snapshot returned no data for %s (%s)",
                        symbol,
                        env["meta"].get("error_class"),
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


# ---------------------------------------------------------------------------
# Job 5: Scheduled script runs (issue #91)
# ---------------------------------------------------------------------------


def refresh_prediction_markets_job() -> None:
    """Snapshot prediction markets + scan for cross-platform arbitrage.

    Thin scheduler shim around ``prediction_arbitrage.run_scheduled_refresh``
    (which owns per-market error handling and swallows its own errors). Wrapped
    again here so an import failure can't crash the scheduler thread.
    """
    try:
        from app.lib import prediction_arbitrage

        prediction_arbitrage.run_scheduled_refresh()
    except Exception:
        logger.exception("Scheduler: refresh_prediction_markets_job failed")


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
                views_runner.run_earnings_summary(symbol, event_date)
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
# Job 7: Market-close view workflows (4:05 PM ET weekdays, issue #154)
# ---------------------------------------------------------------------------


def run_market_close_views_job() -> None:
    """Run every view whose workflow schedule is the market-close slot.

    A no-op when no such view exists. Each view's headless run is isolated so
    one failing workflow can't abort the rest, and the whole job is wrapped so
    an import failure can't crash the scheduler thread.
    """
    try:
        from app.lib.files import views as views_lib
        from app.lib.files.views import SCHEDULE_MARKET_CLOSE

        due = [
            v
            for v in views_lib.list_views()
            if (v.workflow or {}).get("schedule") == SCHEDULE_MARKET_CLOSE
        ]
        if not due:
            return

        logger.info("Scheduler: running %d market-close view(s)", len(due))

        from app.lib import views_runner

        for view in due:
            try:
                views_runner.run_view_workflow(view.slug)
            except Exception:
                logger.exception("Scheduler: market-close view '%s' failed", view.slug)
    except Exception:
        logger.exception("Scheduler: run_market_close_views_job failed")


# ---------------------------------------------------------------------------
# Job 8: Weekly market summary (Fri 4:15 PM ET, issue #155)
# ---------------------------------------------------------------------------


def run_weekly_market_summary_job() -> None:
    """Run the workflow of every view marked with the weekly schedule slot.

    A no-op when no such view exists. Each run is isolated: a view whose agent
    turn crashes is logged and skipped, so one failure can't block the rest or
    crash the scheduler thread.
    """
    try:
        from app.lib import views_runner
        from app.lib.files import views
        from app.lib.files.views import SCHEDULE_WEEKLY

        weekly = [
            v
            for v in views.list_views()
            if v.workflow and v.workflow.get("schedule") == SCHEDULE_WEEKLY
        ]
        if not weekly:
            return

        logger.info("Scheduler: running %d weekly view workflow(s)", len(weekly))
        for view in weekly:
            try:
                views_runner.run_view_workflow(view.slug)
            except Exception:
                logger.exception(
                    "Scheduler: weekly view workflow '%s' failed", view.slug
                )
    except Exception:
        logger.exception("Scheduler: run_weekly_market_summary_job failed")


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

# Job 4b: hourly at :05, 24/7 — prediction markets don't keep NYSE hours.
# Snapshots the top active markets and runs the cross-platform arbitrage scan
# whose result the arbitrage_opportunity alert evaluator reads.
scheduler.add_job(
    refresh_prediction_markets_job,
    CronTrigger(
        minute=5,
        timezone=ET,
    ),
    id="refresh_prediction_markets",
    name="Refresh prediction markets + arbitrage scan",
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

# Job 7: 4:05 PM ET, Mon-Fri — run market-close view workflows just after the
# NYSE close. Coalesce + generous misfire grace so a laptop that missed the
# exact fire (asleep, closed) still runs exactly one market-close pass on wake.
scheduler.add_job(
    run_market_close_views_job,
    CronTrigger(
        day_of_week="mon-fri",
        hour=16,
        minute=5,
        timezone=ET,
    ),
    id="run_market_close_views",
    name="Run market-close view workflows",
    replace_existing=True,
    misfire_grace_time=3 * 3600,
    coalesce=True,
)

# Job 8: Fri 4:15 PM ET — weekly market-summary, just after the close. Runs
# every view marked with the weekly schedule slot. Coalesce + generous
# misfire grace so a laptop that missed Friday still gets exactly one run.
scheduler.add_job(
    run_weekly_market_summary_job,
    CronTrigger(
        day_of_week="fri",
        hour=16,
        minute=15,
        timezone=ET,
    ),
    id="weekly_market_summary",
    name="Weekly market summary",
    replace_existing=True,
    misfire_grace_time=3 * 3600,
    coalesce=True,
)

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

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

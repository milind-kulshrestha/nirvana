"""Calendar dashboard routes — events query + manual refresh.

Serves the calendar cache (``calendar_events``, populated by
``app.lib.calendar_service``) read-only over HTTP, plus a manual refresh
trigger. Auth via ``get_current_user`` only — no StateLog/permission pipeline
(those govern agent tools, not dashboard routes; ETF's ``/refresh`` sets the
precedent).
"""

import datetime
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.calendar_service import refresh_calendar_cache
from app.lib.config_manager import config_manager
from app.models.calendar_event import CalendarEvent
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

# Default look-ahead window when no explicit range is given.
DEFAULT_WINDOW_DAYS = 90


def _serialize(event: CalendarEvent) -> dict:
    """Project a CalendarEvent row to the API shape (short names, nested meta)."""
    return {
        "id": event.id,
        "type": event.event_type,
        "title": event.title,
        "date": event.event_date.isoformat(),
        "time": event.event_time,
        "ticker": event.ticker,
        "importance": event.importance,
        "source": event.source,
        "meta": event.meta_json,
    }


@router.get("/events")
async def events(
    from_: datetime.date | None = Query(None, alias="from"),
    to: datetime.date | None = Query(None),
    type: list[str] | None = Query(None),
    ticker: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return calendar events in ``[from, to]`` with optional type/ticker filters.

    Filters are lenient: ``from``/``to`` default to ``[today, today+90]`` with
    inclusive bounds; ``type`` is repeatable (unknown values match nothing);
    ``ticker`` is a case-insensitive exact match; ``from > to`` yields ``[]``
    (not an error). Results are sorted by ``event_date`` ascending; no
    pagination (the window is bounded).
    """
    today = datetime.date.today()
    start = from_ or today
    end = to or (today + datetime.timedelta(days=DEFAULT_WINDOW_DAYS))

    meta = {"last_refreshed": config_manager.get("calendar.last_refreshed")}

    if start > end:
        return {"events": [], "meta": meta}

    query = db.query(CalendarEvent).filter(
        CalendarEvent.event_date >= start,
        CalendarEvent.event_date <= end,
    )
    if type:
        query = query.filter(CalendarEvent.event_type.in_(type))
    if ticker:
        query = query.filter(func.upper(CalendarEvent.ticker) == ticker.upper())

    rows = query.order_by(CalendarEvent.event_date.asc()).all()
    return {"events": [_serialize(r) for r in rows], "meta": meta}


@router.post("/refresh", status_code=202)
async def refresh(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
):
    """Schedule a calendar cache refresh and return immediately.

    ``refresh_calendar_cache`` is a multi-minute blocking call, so it runs as a
    FastAPI background task rather than inline on the event loop. The UI
    observes completion by polling ``/events`` -> ``meta.last_refreshed``.
    """
    background_tasks.add_task(refresh_calendar_cache)
    return {"status": "started"}

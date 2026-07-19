"""GET /settings/schedule-options exposes the workflow schedule option set for
the frontend picker, single-sourced from views (issue #176)."""

import asyncio

from app.lib.files import views
from app.routes.settings import get_schedule_options


def test_schedule_options_mirror_views_constants():
    opts = asyncio.run(get_schedule_options())

    assert opts["types"] == list(views.SCHEDULE_TYPES)
    assert opts["freqs"] == list(views.SCHEDULE_FREQS)
    assert opts["days_of_week"] == list(views.SCHEDULE_DAYS_OF_WEEK)
    assert opts["event_types"] == list(views.SCHEDULE_EVENT_TYPES)
    assert opts["event_offsets"] == list(views.SCHEDULE_EVENT_OFFSETS)
    assert opts["day_of_month"] == {
        "min": 1,
        "max": views.SCHEDULE_DAY_OF_MONTH_MAX,
        "special": [views.SCHEDULE_DAY_OF_MONTH_LAST],
    }

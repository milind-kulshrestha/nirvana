"""Per-view recurring + event workflow scheduling (issue #176, epic #86).

Replaces the two fixed keyword jobs (market_close / weekly) with one
``CronTrigger`` per recurring view and a daily calendar sweep for event views.
"""

from types import SimpleNamespace

import pytest

from app.lib import scheduler as sched
from app.lib.files import views

EVENING, MORNING = views.SCHEDULE_EVENT_OFFSETS


def _view(slug, schedule, *, subjects=None):
    workflow = {"prompt": "x", "schedule": schedule} if schedule else None
    return SimpleNamespace(slug=slug, workflow=workflow, subjects=subjects or [])


@pytest.fixture
def clean_view_jobs():
    """Remove any per-view jobs the sync leaves behind, before and after a test."""
    _purge = lambda: [
        j.remove()
        for j in sched.scheduler.get_jobs()
        if j.id.startswith("view_workflow:")
    ]
    _purge()
    yield
    _purge()


# --- Retirement of the old fixed jobs --------------------------------------


def test_legacy_keyword_jobs_removed():
    assert sched.scheduler.get_job("run_market_close_views") is None
    assert sched.scheduler.get_job("weekly_market_summary") is None


# --- Recurring: one CronTrigger per view -----------------------------------


def test_sync_registers_recurring_view_job(monkeypatch, clean_view_jobs):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view(
                "q-close",
                {
                    "type": "recurring",
                    "freq": "weekly",
                    "day_of_week": "fri",
                    "time": "16:15",
                },
            )
        ],
    )
    sched.sync_view_schedules()

    job = sched.scheduler.get_job("view_workflow:q-close")
    assert job is not None
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["day_of_week"] == "fri"
    assert fields["hour"] == "16"
    assert fields["minute"] == "15"
    assert str(job.trigger.timezone) == "America/New_York"


def test_sync_prunes_removed_view_job(monkeypatch, clean_view_jobs):
    view = _view("gone", {"type": "recurring", "freq": "daily", "time": "07:00"})
    monkeypatch.setattr("app.lib.files.views.list_views", lambda: [view])
    sched.sync_view_schedules()
    assert sched.scheduler.get_job("view_workflow:gone") is not None

    monkeypatch.setattr("app.lib.files.views.list_views", lambda: [])
    sched.sync_view_schedules()
    assert sched.scheduler.get_job("view_workflow:gone") is None


def test_sync_ignores_event_and_scheduleless_views(monkeypatch, clean_view_jobs):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view("evt", {"type": "event", "on": "earnings", "when": EVENING}),
            _view("static", None),
        ],
    )
    sched.sync_view_schedules()
    assert [
        j for j in sched.scheduler.get_jobs() if j.id.startswith("view_workflow:")
    ] == []


def test_recurring_job_invokes_runner(monkeypatch):
    ran = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug, **_: ran.append(slug)
    )
    sched.run_view_workflow_job("some-view")
    assert ran == ["some-view"]


# --- Event: daily calendar sweep off the view's own subjects ----------------


def test_event_job_runs_when_a_subject_reports(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view(
                "chip-earnings",
                {"type": "event", "on": "earnings", "when": EVENING},
                subjects=["NVDA", "AMD"],
            )
        ],
    )
    monkeypatch.setattr(sched, "_tickers_with_event_on", lambda et, d: {"AMD"})

    ran = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug, **_: ran.append(slug)
    )
    sched.run_event_view_workflows_job(EVENING)
    assert ran == ["chip-earnings"]


def test_event_job_noop_when_no_subject_reports(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view(
                "chip-earnings",
                {"type": "event", "on": "earnings", "when": EVENING},
                subjects=["NVDA"],
            )
        ],
    )
    monkeypatch.setattr(sched, "_tickers_with_event_on", lambda et, d: {"AAPL"})

    ran = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug, **_: ran.append(slug)
    )
    sched.run_event_view_workflows_job(EVENING)
    assert ran == []


def test_event_job_only_matches_its_offset(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view(
                "morning-view",
                {"type": "event", "on": "earnings", "when": MORNING},
                subjects=["NVDA"],
            )
        ],
    )
    monkeypatch.setattr(sched, "_tickers_with_event_on", lambda et, d: {"NVDA"})

    ran = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug, **_: ran.append(slug)
    )
    # The evening sweep must not fire a next_morning view.
    sched.run_event_view_workflows_job(EVENING)
    assert ran == []


def test_event_sweep_jobs_registered():
    evening = sched.scheduler.get_job("event_views_evening")
    morning = sched.scheduler.get_job("event_views_morning")
    assert evening is not None and morning is not None
    for job in (evening, morning):
        assert str(job.trigger.timezone) == "America/New_York"
        fields = {f.name: str(f) for f in job.trigger.fields}
        assert fields["day_of_week"] == "mon-fri"

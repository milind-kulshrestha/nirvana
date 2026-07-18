"""The weekly market-summary scheduler job runs weekly-scheduled view workflows."""

from types import SimpleNamespace

from app.lib import scheduler as scheduler_module


def _view(slug, schedule):
    """A minimal stand-in for files.views.View with a workflow.schedule."""
    return SimpleNamespace(slug=slug, workflow={"schedule": schedule, "prompt": "x"})


def test_weekly_summary_job_registered_friday_415pm_et():
    job = scheduler_module.scheduler.get_job("weekly_market_summary")
    assert job is not None
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["day_of_week"] == "fri"
    assert fields["hour"] == "16"
    assert fields["minute"] == "15"
    assert str(job.trigger.timezone) == "America/New_York"
    assert job.coalesce is True


def test_job_runs_only_weekly_views(monkeypatch):
    views = [
        _view("weekly-market-summary", "weekly"),
        _view("daily-thing", "daily"),
        _view("no-schedule", None),
        _view("another-weekly", "weekly"),
    ]
    monkeypatch.setattr("app.lib.files.views.list_views", lambda: views)

    ran = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug: ran.append(slug)
    )

    scheduler_module.run_weekly_market_summary_job()
    assert ran == ["weekly-market-summary", "another-weekly"]


def test_job_is_noop_when_no_weekly_views(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [_view("daily-thing", "daily"), _view("none", None)],
    )
    called = {"hit": False}
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow",
        lambda slug: called.__setitem__("hit", True),
    )

    scheduler_module.run_weekly_market_summary_job()
    assert called["hit"] is False


def test_job_swallows_errors_per_view(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [_view("a", "weekly"), _view("b", "weekly")],
    )

    ran = []

    def runner(slug):
        if slug == "a":
            raise RuntimeError("agent turn crashed")
        ran.append(slug)

    monkeypatch.setattr("app.lib.views_runner.run_view_workflow", runner)

    # Must not raise, and a crashing view must not block the next one.
    scheduler_module.run_weekly_market_summary_job()
    assert ran == ["b"]

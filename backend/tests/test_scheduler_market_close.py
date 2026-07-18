"""The market-close view-workflow scheduler job (issue #154, epic #86)."""

from types import SimpleNamespace

from app.lib import scheduler as scheduler_module


def _view(slug, schedule):
    """Minimal stand-in for a View with a workflow schedule."""
    workflow = {"prompt": "x", "schedule": schedule} if schedule else None
    return SimpleNamespace(slug=slug, workflow=workflow)


def test_market_close_job_registered_after_close():
    job = scheduler_module.scheduler.get_job("run_market_close_views")
    assert job is not None
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["day_of_week"] == "mon-fri"
    assert fields["hour"] == "16"
    assert fields["minute"] == "5"
    assert str(job.trigger.timezone) == "America/New_York"
    assert job.coalesce is True


def test_job_runs_only_market_close_views(monkeypatch):
    views = [
        _view("daily-market-summary", "market_close"),
        _view("morning-brief", "market_open"),
        _view("static-dashboard", None),
    ]
    monkeypatch.setattr("app.lib.files.views.list_views", lambda: views)

    ran: list[str] = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug: ran.append(slug)
    )

    scheduler_module.run_market_close_views_job()
    assert ran == ["daily-market-summary"]


def test_job_is_noop_when_no_market_close_views(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [_view("morning-brief", "market_open")],
    )

    ran: list[str] = []
    monkeypatch.setattr(
        "app.lib.views_runner.run_view_workflow", lambda slug: ran.append(slug)
    )

    scheduler_module.run_market_close_views_job()
    assert ran == []


def test_job_swallows_per_view_errors(monkeypatch):
    monkeypatch.setattr(
        "app.lib.files.views.list_views",
        lambda: [
            _view("boom", "market_close"),
            _view("ok", "market_close"),
        ],
    )

    ran: list[str] = []

    def runner(slug):
        if slug == "boom":
            raise RuntimeError("agent turn crashed")
        ran.append(slug)

    monkeypatch.setattr("app.lib.views_runner.run_view_workflow", runner)

    # One bad view must not abort the rest, and must not crash the thread.
    scheduler_module.run_market_close_views_job()
    assert ran == ["ok"]

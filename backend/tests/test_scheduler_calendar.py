"""The daily calendar-refresh scheduler job is registered and wired correctly."""

from app.lib import scheduler as scheduler_module


def test_refresh_calendar_job_registered_at_5am_et():
    job = scheduler_module.scheduler.get_job("refresh_calendar")
    assert job is not None
    # CronTrigger stores its fields by name; verify the 5:00 AM schedule.
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["hour"] == "5"
    assert fields["minute"] == "0"
    assert str(job.trigger.timezone) == "America/New_York"


def test_refresh_calendar_invokes_service(monkeypatch):
    called = {}

    def fake_refresh(*args, **kwargs):
        called["hit"] = True
        return {"inserted": 0, "updated": 0}

    monkeypatch.setattr("app.lib.calendar_service.refresh_calendar_cache", fake_refresh)
    scheduler_module.refresh_calendar()
    assert called.get("hit") is True


def test_refresh_calendar_swallows_errors(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("calendar source down")

    monkeypatch.setattr("app.lib.calendar_service.refresh_calendar_cache", boom)
    # Must not raise — a failing job can't crash the scheduler thread.
    scheduler_module.refresh_calendar()

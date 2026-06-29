"""The alert-evaluation scheduler job is registered and wired (issue #78)."""

from app.lib import scheduler as scheduler_module


def test_evaluate_alerts_job_registered_during_market_hours():
    job = scheduler_module.scheduler.get_job("evaluate_alerts")
    assert job is not None
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["day_of_week"] == "mon-fri"
    assert str(job.trigger.timezone) == "America/New_York"


def test_evaluate_alerts_job_calls_runner(monkeypatch):
    called = {}

    def fake_run():
        called["hit"] = True

    monkeypatch.setattr("app.lib.alerts.evaluation.run_alert_evaluation", fake_run)
    scheduler_module.evaluate_alerts_job()
    assert called.get("hit") is True


def test_evaluate_alerts_job_swallows_errors(monkeypatch):
    def boom():
        raise RuntimeError("market data down")

    monkeypatch.setattr("app.lib.alerts.evaluation.run_alert_evaluation", boom)
    # Must not raise — a failing job can't crash the scheduler thread.
    scheduler_module.evaluate_alerts_job()

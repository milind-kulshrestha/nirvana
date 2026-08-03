"""Tests for GET /api/scheduler/jobs."""

from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes.auth import get_current_user
from app.models.user import User


def _fake_jobs():
    def make_job(job_id, name, trigger_str):
        job = MagicMock()
        job.id = job_id
        job.name = name
        job.next_run_time = None
        trigger = MagicMock()
        trigger.__str__ = lambda self: trigger_str
        trigger.fields = []
        job.trigger = trigger
        return job

    return [
        make_job(
            "daily_briefing",
            "Daily market intelligence briefing",
            "cron[day_of_week='mon-fri', hour='6', minute='45', timezone='America/New_York']",
        ),
        make_job(
            "refresh_quotes",
            "Refresh watchlist quotes",
            "cron[day_of_week='mon-fri', hour='9-15', minute='0,15,30,45', timezone='America/New_York']",
        ),
        make_job(
            "view_workflow:semis",
            "Semis weekly run",
            "cron[day_of_week='mon', hour='6', minute='0', timezone='America/New_York']",
        ),
        make_job(
            "earnings_summary",
            "Post-earnings summaries",
            "cron[day_of_week='mon-fri', hour='22', minute='0', timezone='America/New_York']",
        ),
    ]


def _make_client(monkeypatch):
    from app.routes import scheduler as scheduler_routes

    import app.lib.scheduler as sched_module

    mock_scheduler = MagicMock()
    mock_scheduler.get_jobs.return_value = _fake_jobs()
    monkeypatch.setattr(sched_module, "scheduler", mock_scheduler)

    user = User(id=1, email="local@nirvana.app", password_hash="x")
    test_app = FastAPI()
    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.include_router(scheduler_routes.router, prefix="/api/scheduler")
    return TestClient(test_app)


def test_list_jobs_returns_200(monkeypatch):
    client = _make_client(monkeypatch)
    resp = client.get("/api/scheduler/jobs")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) == 4


def test_each_job_has_required_fields(monkeypatch):
    client = _make_client(monkeypatch)
    for job in client.get("/api/scheduler/jobs").json():
        assert {
            "id",
            "name",
            "type",
            "next_run_time",
            "trigger",
            "cron_fields",
        } <= job.keys()


def test_daily_briefing_classified_agentic(monkeypatch):
    client = _make_client(monkeypatch)
    job = next(
        j
        for j in client.get("/api/scheduler/jobs").json()
        if j["id"] == "daily_briefing"
    )
    assert job["type"] == "agentic"


def test_refresh_quotes_classified_non_agentic(monkeypatch):
    client = _make_client(monkeypatch)
    job = next(
        j
        for j in client.get("/api/scheduler/jobs").json()
        if j["id"] == "refresh_quotes"
    )
    assert job["type"] == "non_agentic"


def test_view_workflow_prefix_classified_agentic(monkeypatch):
    client = _make_client(monkeypatch)
    job = next(
        j
        for j in client.get("/api/scheduler/jobs").json()
        if j["id"].startswith("view_workflow:")
    )
    assert job["type"] == "agentic"


def test_agentic_jobs_sorted_before_non_agentic(monkeypatch):
    client = _make_client(monkeypatch)
    types = [j["type"] for j in client.get("/api/scheduler/jobs").json()]
    last_agentic = max((i for i, t in enumerate(types) if t == "agentic"), default=-1)
    first_non_agentic = min(
        (i for i, t in enumerate(types) if t == "non_agentic"), default=len(types)
    )
    assert last_agentic < first_non_agentic, f"Sort order wrong: {types}"


def test_cron_fields_extracted_from_trigger_string(monkeypatch):
    client = _make_client(monkeypatch)
    job = next(
        j
        for j in client.get("/api/scheduler/jobs").json()
        if j["id"] == "daily_briefing"
    )
    assert job["cron_fields"]["day_of_week"] == "mon-fri"
    assert job["cron_fields"]["hour"] == "6"
    assert job["cron_fields"]["minute"] == "45"

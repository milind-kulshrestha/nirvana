"""Tests for the briefing REST API (issue #98, Phase 3)."""

import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.briefing import BriefingRun
from app.models.user import User
from app.routes import briefing as briefing_routes
from app.routes.auth import get_current_user


def _make_client():
    import app.models  # noqa: F401 — register all ORM models on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    seed = Session()
    seed.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    seed.commit()
    seed.close()

    test_app = FastAPI()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    user = User(id=1, email="local@nirvana.app", password_hash="x")
    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.include_router(briefing_routes.router, prefix="/api/briefing")
    client = TestClient(test_app)
    client._Session = Session
    return client


def test_latest_empty():
    client = _make_client()
    resp = client.get("/api/briefing/latest")
    assert resp.status_code == 200
    assert resp.json() == {"run_date": None, "status": None}


def test_latest_returns_most_recent_run():
    client = _make_client()
    db = client._Session()
    db.add(
        BriefingRun(
            user_id=1,
            run_date=datetime.date(2026, 7, 5),
            status="completed",
            completed_at=datetime.datetime(2026, 7, 5, 11, 0),
        )
    )
    db.add(
        BriefingRun(
            user_id=1,
            run_date=datetime.date(2026, 7, 6),
            status="failed",
            error="view not saved",
        )
    )
    db.commit()
    db.close()

    body = client.get("/api/briefing/latest").json()
    assert body["run_date"] == "2026-07-06"
    assert body["status"] == "failed"
    assert body["error"] == "view not saved"
    assert body["view_slug"] == "daily-briefing"


def test_trigger_run_returns_immediately(monkeypatch):
    calls = []

    from app.lib.briefing import runner

    monkeypatch.setattr(
        runner,
        "run_daily_briefing",
        lambda force=False, **kw: calls.append(force),
    )
    client = _make_client()
    resp = client.post("/api/briefing/run?force=true")
    assert resp.status_code == 200
    assert resp.json()["status"] == "started"
    import time

    for _ in range(50):  # thread runs async; give it a beat
        if calls:
            break
        time.sleep(0.02)
    assert calls == [True]

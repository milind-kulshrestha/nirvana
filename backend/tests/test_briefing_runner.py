"""Tests for the daily briefing runner (issue #98, Phase 3).

The agent turn is driven through a fake InvestmentAgent with a canned async
stream (no LiteLLM), the view-freshness check is stubbed, and feeds are
injected — the runner's orchestration (locking, staging, statuses, permission
merge, force) is what's under test.
"""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.lib.briefing.runner as runner
from app.database import Base
from app.models.briefing import BriefingRun, Signal
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User

RUN_DATE = datetime.date(2026, 7, 6)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


class FakeAgent:
    """Stands in for InvestmentAgent: records its config, streams canned events."""

    instances: list = []
    events: list = [{"type": "done", "content": "Briefing saved.", "usage": {}}]

    def __init__(
        self, user_id, db, conversation_id=None, model=None, config=None, trigger=None
    ):
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.config = config
        FakeAgent.instances.append(self)

    async def stream_response(self, messages, resume_context=None):
        for event in FakeAgent.events:
            yield event


@pytest.fixture
def patched(monkeypatch, db):
    FakeAgent.instances = []
    FakeAgent.events = [{"type": "done", "content": "Briefing saved.", "usage": {}}]
    monkeypatch.setattr(runner, "InvestmentAgent", FakeAgent)
    monkeypatch.setattr(runner, "_view_saved_fresh", lambda slug, since: True)
    return monkeypatch


REGIME = {
    "as_of": "2026-07-06T13:00:00+00:00",
    "regime": "risk-off",
    "score": 38,
    "components": [],
    "meta": {"provider": "computed", "fetched_at": "t", "inputs_stale": []},
}


def _run(db, **kw):
    kw.setdefault("run_date", RUN_DATE)
    kw.setdefault("fetch", lambda: [])
    kw.setdefault("regime", lambda db, user_id: REGIME)
    return runner.run_daily_briefing(db=db, **kw)


def test_happy_path_completes(db, patched):
    result = _run(db)
    assert result["status"] == "completed"

    row = db.query(BriefingRun).one()
    assert row.status == "completed"
    assert row.completed_at is not None
    assert row.view_slug == "daily-briefing"

    conv = db.query(Conversation).one()
    assert conv.agent_slug == "daily-briefing"
    assert conv.skill_slugs == ["view-authoring"]
    assert row.conversation_id == conv.id
    roles = [m.role for m in db.query(Message).order_by(Message.id).all()]
    assert roles == ["user", "assistant"]


def test_permission_merge_locks_down_headless_run(db, patched):
    _run(db)
    config = FakeAgent.instances[0].config
    perms = config.permissions_config["permissions"]
    # save_view folded into the workspace composite (#223); the run must allow
    # the composite or the briefing silently never persists its view.
    assert "workspace" in perms["allow"]
    assert "record_signals" in perms["allow"]
    for denied in ("execute_python", "run_script", "save_script", "propose_action"):
        assert denied in perms["deny"]
    assert not hasattr(config, "max_tokens_per_reply")
    assert config.session_memory_enabled is False


def test_briefing_prompt_directs_workspace_save(db, patched):
    """The headless briefing prompt names the workspace save op, not the removed
    save_view tool — else the agent is told to call a tool that no longer exists
    and the briefing never persists (#223 capability preservation)."""
    _run(db)
    user_msg = db.query(Message).filter(Message.role == "user").first()
    assert "workspace" in user_msg.content
    assert "save_view" not in user_msg.content


def test_same_day_rerun_skips(db, patched):
    _run(db)
    result = _run(db)
    assert result["status"] == "skipped"
    assert db.query(BriefingRun).count() == 1
    assert len(FakeAgent.instances) == 1


def test_force_reruns(db, patched):
    _run(db)
    run_id = db.query(BriefingRun).one().id
    db.add(
        Signal(
            user_id=1,
            run_id=run_id,
            run_date=RUN_DATE,
            subject="NVDA",
            subject_type="symbol",
            signal_type="guidance",
            evidence="stale signal from the superseded run",
        )
    )
    db.commit()

    result = _run(db, force=True)
    assert result["status"] == "completed"
    assert db.query(BriefingRun).count() == 1  # row reused, unique guard holds
    # superseded run's signals replaced; this run's one __regime__ row remains
    assert db.query(Signal).filter(Signal.subject != "__regime__").count() == 0
    assert db.query(Signal).filter(Signal.subject == "__regime__").count() == 1
    assert len(FakeAgent.instances) == 2


def test_error_event_marks_failed(db, patched):
    FakeAgent.events = [{"type": "error", "message": "API error: boom"}]
    result = _run(db)
    assert result["status"] == "failed"
    row = db.query(BriefingRun).one()
    assert row.status == "failed"
    assert "boom" in row.error


def test_missing_view_marks_failed(db, patched):
    patched.setattr(runner, "_view_saved_fresh", lambda slug, since: False)
    result = _run(db)
    assert result["status"] == "failed"
    assert "view" in db.query(BriefingRun).one().error.lower()


def test_fetch_failure_is_not_fatal(db, patched):
    def exploding_fetch():
        raise RuntimeError("network down")

    result = _run(db, fetch=exploding_fetch)
    assert result["status"] == "completed"  # quiet day, not a failure


# --- market regime (#181) -----------------------------------------------------


def test_records_one_regime_signal_per_run(db, patched):
    _run(db)
    row = db.query(Signal).filter(Signal.subject == "__regime__").one()
    assert row.subject_type == "theme"
    assert row.signal_type == "regime"
    assert row.score == 38
    assert '"risk-off"' in row.evidence
    run = db.query(BriefingRun).one()
    assert row.run_id == run.id
    assert run.signal_count == 0  # regime row isn't an LLM-scored signal


def test_regime_failure_does_not_fail_run(db, patched):
    def boom(db, user_id):
        raise RuntimeError("yahoo down")

    assert _run(db, regime=boom)["status"] == "completed"
    assert db.query(Signal).count() == 0


def test_run_allows_market_internals_and_contract_calls_it():
    from pathlib import Path

    assert "get_market_internals" in runner.RUN_ALLOW
    contract = (
        Path(__file__).parent.parent / "data/starter_agents/daily-briefing.md"
    ).read_text()
    assert "get_market_internals" in contract

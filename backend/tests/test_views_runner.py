"""Tests for the view-workflow runner (epic #86, issue #152).

A view with a ``workflow`` block can be re-run headlessly: the runner rebuilds
the same agent a user would pick interactively (persona + skills + rules) and
drives one ``InvestmentAgent`` turn. The agent turn is faked (no LiteLLM); what
is under test is that the synthetic Conversation carries the workflow's persona
selectors, and that run statuses transition correctly.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import views

    views._cache.clear()
    views._cache_loaded = False
    views._cache_fingerprint = (0.0, 0)
    yield tmp_path


@pytest.fixture
def db():
    from app.database import Base
    from app.models.user import User

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


class FakeAgent:
    """Stands in for InvestmentAgent; streams one canned 'done' event."""

    instances: list = []
    events: list = [{"type": "done", "content": "Ran the workflow.", "usage": {}}]

    def __init__(
        self, user_id, db, conversation_id=None, model=None, config=None, trigger=None
    ):
        self.conversation_id = conversation_id
        self.config = config
        self.trigger = trigger
        FakeAgent.instances.append(self)

    async def stream_response(self, messages, resume_context=None):
        for event in FakeAgent.events:
            yield event


@pytest.fixture
def patched(monkeypatch):
    import app.lib.views_runner as runner

    FakeAgent.instances = []
    FakeAgent.events = [{"type": "done", "content": "Ran the workflow.", "usage": {}}]
    monkeypatch.setattr(runner, "InvestmentAgent", FakeAgent)
    return runner


def _save_view_with_workflow(**wf_overrides):
    from app.lib.files import views

    workflow = {
        "prompt": "Weekly macro summary.",
        "model": "anthropic/claude-sonnet-4-6",
        "agent_slug": "macro-strategist",
        "skill_slugs": ["yield-curve-read"],
        "custom_instruction_slugs": ["no-hype"],
    }
    workflow.update(wf_overrides)
    views.save_view(
        "macro",
        {
            "title": "Macro",
            "blocks": [{"kind": "markdown", "content": "## Macro"}],
            "workflow": workflow,
        },
    )


def test_run_view_workflow_sets_persona_selectors_on_conversation(db, patched):
    from app.models.conversation import Conversation

    _save_view_with_workflow()

    result = patched.run_view_workflow("macro", db=db)

    assert result.status == "completed"
    conv = db.query(Conversation).one()
    assert conv.agent_slug == "macro-strategist"
    assert conv.skill_slugs == ["yield-curve-read"]
    assert conv.custom_instruction_slugs == ["no-hype"]
    assert conv.model == "anthropic/claude-sonnet-4-6"
    assert not hasattr(FakeAgent.instances[0].config, "max_tokens_per_reply")


def test_run_view_workflow_uses_prompt_as_user_message(db, patched):
    from app.models.message import Message

    _save_view_with_workflow(prompt="Do the weekly macro thing.")

    patched.run_view_workflow("macro", db=db)

    user_msg = db.query(Message).filter(Message.role == "user").one()
    assert user_msg.content == "Do the weekly macro thing."


def test_run_view_workflow_marks_failed_on_agent_error(db, patched):
    _save_view_with_workflow()
    FakeAgent.events = [{"type": "error", "message": "boom"}]

    result = patched.run_view_workflow("macro", db=db)

    assert result.status == "failed"
    assert "boom" in result.error


# ---------------------------------------------------------------------------
# last_run stamp: the in-memory _runs registry is wiped on sidecar restart, so
# the outcome is persisted on the view file — the single source /workflows and
# the config page read for "last run".
# ---------------------------------------------------------------------------


def test_run_view_workflow_stamps_last_run_on_view(db, patched):
    from app.lib.files import views

    _save_view_with_workflow()

    result = patched.run_view_workflow("macro", db=db)

    saved = views.get_view("macro")
    assert saved.last_run is not None, "run left no last_run stamp on the view"
    assert saved.last_run["status"] == "completed"
    assert saved.last_run["completed_at"] == result.completed_at.isoformat()
    # …and it reaches the API layer both surfaces read.
    assert saved.to_dict()["last_run"]["status"] == "completed"
    assert saved.summary()["last_run"]["status"] == "completed"


def test_run_view_workflow_last_run_records_failure(db, patched):
    from app.lib.files import views

    _save_view_with_workflow()
    FakeAgent.events = [{"type": "error", "message": "boom"}]

    patched.run_view_workflow("macro", db=db)

    assert views.get_view("macro").last_run["status"] == "failed"


def test_run_view_workflow_last_run_preserves_workflow_and_blocks(db, patched):
    """Stamping last_run is a full-replace save; it must not drop the workflow
    or the freshly-generated content."""
    from app.lib.files import views

    _save_view_with_workflow()

    patched.run_view_workflow("macro", db=db)

    saved = views.get_view("macro")
    assert saved.workflow is not None
    assert saved.workflow["agent_slug"] == "macro-strategist"
    assert saved.blocks == [{"kind": "markdown", "content": "## Macro"}]


def test_run_view_workflow_substitutes_subject_tokens(db, patched):
    from app.lib.files import views
    from app.models.message import Message

    _save_view_with_workflow(prompt="Analyze {{subject}} across {{subjects}}.")
    # add subjects to the saved view
    view = views.get_view("macro")
    views.save_view("macro", {**view.to_dict(), "subjects": ["NVDA", "AMD"]})

    patched.run_view_workflow("macro", db=db)

    user_msg = db.query(Message).filter(Message.role == "user").one()
    assert user_msg.content == "Analyze NVDA across NVDA, AMD."


def test_run_view_workflow_empty_subject_when_absent(db, patched):
    from app.models.message import Message

    _save_view_with_workflow(prompt="Subject is [{{subject}}].")

    patched.run_view_workflow("macro", db=db)

    user_msg = db.query(Message).filter(Message.role == "user").one()
    assert user_msg.content == "Subject is []."


def test_run_view_workflow_passes_through_without_tokens(db, patched):
    from app.lib.files import views
    from app.models.message import Message

    _save_view_with_workflow(prompt="No tokens here.")
    view = views.get_view("macro")
    views.save_view("macro", {**view.to_dict(), "subjects": ["NVDA"]})

    patched.run_view_workflow("macro", db=db)

    user_msg = db.query(Message).filter(Message.role == "user").one()
    assert user_msg.content == "No tokens here."


def test_run_view_workflow_no_workflow_raises(db, patched):
    from app.lib.files import views

    views.save_view(
        "plain", {"title": "Plain", "blocks": [{"kind": "markdown", "content": "hi"}]}
    )

    with pytest.raises(patched.NoWorkflowError):
        patched.run_view_workflow("plain", db=db)


# ---------------------------------------------------------------------------
# Tool policy: workflow.tools merges over runner defaults (issue #173)
# ---------------------------------------------------------------------------


@pytest.fixture
def no_user_perms(monkeypatch):
    """config_manager with an empty permissions block."""
    import app.lib.views_runner as runner

    class _CM:
        @staticmethod
        def get_all():
            return {"permissions": {"allow": [], "deny": []}}

    import app.lib.config_manager as cm

    monkeypatch.setattr(cm, "config_manager", _CM)
    return runner


def test_merged_permissions_defaults(no_user_perms):
    """With no workflow tools, the runner defaults come through unchanged."""
    perms = no_user_perms._merged_permissions()["permissions"]
    assert set(no_user_perms.RUN_ALLOW) <= set(perms["allow"])
    assert set(no_user_perms.RUN_DENY) <= set(perms["deny"])


def test_run_allow_folds_note_tools_into_workspace():
    """save_view/save_research folded into the workspace composite (#223): the
    composite is the allowed headless save surface; the legacy names are gone."""
    import app.lib.views_runner as runner

    assert "workspace" in runner.RUN_ALLOW
    assert "save_view" not in runner.RUN_ALLOW
    assert "save_research" not in runner.RUN_ALLOW


def test_earnings_workflow_prompt_directs_workspace_save():
    """The synthetic earnings-summary prompt instructs the headless agent via the
    workspace save op, not the removed save_view tool (#223)."""
    from app.lib.views_runner import _earnings_summary_workflow

    prompt = _earnings_summary_workflow("AAPL", "2026-08-11", "earnings-aapl")["prompt"]
    assert "workspace" in prompt
    assert "save_view" not in prompt


def test_workflow_allow_lifts_runner_default_deny(no_user_perms):
    """A workflow speaks with user authority: its allow lifts a runner-default
    deny so the run can, e.g., run_script."""
    perms = no_user_perms._merged_permissions({"allow": ["run_script"]})["permissions"]
    assert "run_script" not in perms["deny"]
    assert "run_script" in perms["allow"]
    # untouched runner denies stay denied
    assert "execute_python" in perms["deny"]


def test_user_config_deny_is_absolute(monkeypatch):
    """A workflow allow can NOT lift a user-config deny — that's absolute."""
    import app.lib.config_manager as cm
    import app.lib.views_runner as runner

    class _CM:
        @staticmethod
        def get_all():
            return {"permissions": {"allow": [], "deny": ["run_script"]}}

    monkeypatch.setattr(cm, "config_manager", _CM)
    perms = runner._merged_permissions({"allow": ["run_script"]})["permissions"]
    assert "run_script" in perms["deny"]  # user deny wins over workflow allow


def test_workflow_deny_added(no_user_perms):
    """A workflow deny adds to the deny set (deny beats allow downstream)."""
    perms = no_user_perms._merged_permissions({"deny": ["get_news_items"]})[
        "permissions"
    ]
    assert "get_news_items" in perms["deny"]

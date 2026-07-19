"""save_view tool schema advertises the optional ``workflow`` block (#159).

Doc-level contract: the agent can only attach a workflow to a view if the
save_view tool description tells it the block exists and names its fields and
the ``{{subject}}`` / ``{{subjects}}`` tokens (#158).
"""

from app.lib.agent.tools import TOOL_DEFINITIONS


def _save_view_def() -> dict:
    return next(d for d in TOOL_DEFINITIONS if d["name"] == "save_view")


def _save_view_description() -> str:
    return _save_view_def()["description"]


def _view_prop_description() -> str:
    return _save_view_def()["input_schema"]["properties"]["view"]["description"]


def test_save_view_documents_workflow_object():
    desc = _save_view_description()
    assert "workflow" in desc
    # the block's shape: prompt required, schedule + model optional
    assert "prompt" in desc
    assert "schedule" in desc
    assert "model" in desc


def test_save_view_documents_subject_tokens():
    desc = _save_view_description()
    assert "{{subject}}" in desc
    assert "{{subjects}}" in desc


def test_save_view_documents_run_endpoint():
    # the view object description notes workflow drives re-runs via the /run route
    desc = _view_prop_description()
    assert "workflow" in desc
    assert "/api/files/views/{slug}/run" in desc


# ---------------------------------------------------------------------------
# The advertised schema must cover the whole contract and stay in sync with the
# view-authoring skill (issue #173). If a workflow key is added to the
# validator but not advertised, these fail.
# ---------------------------------------------------------------------------

from pathlib import Path  # noqa: E402

from app.lib.files.views import _WORKFLOW_KEYS  # noqa: E402

_SKILL = (
    Path(__file__).resolve().parents[1] / "data/starter_skills/view-authoring/SKILL.md"
)


def test_save_view_description_covers_every_workflow_key():
    desc = _save_view_description()
    for key in _WORKFLOW_KEYS:
        assert key in desc, f"save_view description omits workflow key {key!r}"


def test_view_authoring_skill_covers_every_workflow_key():
    text = _SKILL.read_text()
    for key in _WORKFLOW_KEYS:
        assert key in text, f"view-authoring skill omits workflow key {key!r}"


def test_docs_do_not_advertise_cron():
    """Cron strings silently never run (the scheduler takes keyword slots), so no
    surface may teach them."""
    assert "cron" not in _save_view_description().lower()
    assert "cron" not in _SKILL.read_text().lower()

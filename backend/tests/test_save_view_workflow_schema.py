"""The live save tool must advertise the optional ``workflow`` block (#159).

The four legacy note tools (save_view/get_view/save_research/get_research) folded
into the ``workspace`` composite (#223). The workflow-authoring contract that used
to live on ``save_view`` now lives on ``workspace``: its always-present tool
surface is what teaches the agent that a saved view may carry a workflow, names
the block's fields and the ``{{subject}}`` / ``{{subjects}}`` tokens (#158), and
stays in sync with the ``_WORKFLOW_KEYS`` validator and the view-authoring skill
(#173).

This guards the LIVE tool (built via ``build_builtin_registry``), not a static
schema list — so it can't go false-green against a dead definition again. A
workflow key added to the validator but not advertised here fails.
"""

from pathlib import Path

from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.files.views import _WORKFLOW_KEYS


def _workspace_description() -> str:
    return build_builtin_registry().get("workspace").description


def _view_prop_description() -> str:
    schema = build_builtin_registry().get("workspace").input_schema
    return schema["properties"]["view"]["description"]


def test_save_documents_workflow_object():
    desc = _workspace_description()
    assert "workflow" in desc
    # the block's shape: prompt required, schedule + model optional
    assert "prompt" in desc
    assert "schedule" in desc
    assert "model" in desc


def test_save_documents_subject_tokens():
    desc = _workspace_description()
    assert "{{subject}}" in desc
    assert "{{subjects}}" in desc


def test_view_prop_documents_run_endpoint():
    # the view param description notes workflow drives re-runs via the /run route
    desc = _view_prop_description()
    assert "workflow" in desc
    assert "/api/files/views/{slug}/run" in desc


# ---------------------------------------------------------------------------
# The advertised schema must cover the whole contract and stay in sync with the
# view-authoring skill (issue #173). If a workflow key is added to the
# validator but not advertised, these fail.
# ---------------------------------------------------------------------------

_SKILL = (
    Path(__file__).resolve().parents[1] / "data/starter_skills/view-authoring/SKILL.md"
)


def test_save_description_covers_every_workflow_key():
    desc = _workspace_description()
    for key in _WORKFLOW_KEYS:
        assert key in desc, f"workspace description omits workflow key {key!r}"


def test_view_authoring_skill_covers_every_workflow_key():
    text = _SKILL.read_text()
    for key in _WORKFLOW_KEYS:
        assert key in text, f"view-authoring skill omits workflow key {key!r}"


def test_docs_do_not_advertise_cron():
    """Cron strings silently never run (the scheduler takes keyword slots), so no
    surface may teach them."""
    assert "cron" not in _workspace_description().lower()
    assert "cron" not in _SKILL.read_text().lower()

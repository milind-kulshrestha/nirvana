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

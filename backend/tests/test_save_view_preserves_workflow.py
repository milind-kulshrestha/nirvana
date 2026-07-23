"""A workflow run rewrites its own view via save_view but — led by the runner
prompt — omits the ``workflow`` block. save_view is a full replace, so the
automation was destroyed on first run and the view dropped off /workflows.

handle_save_view must carry an existing workflow forward when the incoming
payload omits one; an explicit workflow in the payload still wins.
"""

from __future__ import annotations

import asyncio

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp dir and reset the views cache."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import views

    views._cache.clear()
    views._cache_loaded = False
    views._cache_fingerprint = (0.0, 0)

    yield tmp_path


def _ctx():
    from app.lib.agent.tool_protocol import ToolContext

    # conversation_id=None → the persona snapshot is a no-op, so no DB needed.
    return ToolContext(db=None, user_id=1, conversation_id=None)


def _seed_workflow_view(slug: str):
    from app.lib.files import views as views_lib

    return views_lib.save_view(
        slug,
        {
            "schema_version": 1,
            "title": "Daily",
            "blocks": [{"kind": "markdown", "content": "seed"}],
            "workflow": {
                "prompt": "Rewrite me daily.",
                "schedule": {"type": "recurring", "freq": "daily", "time": "16:05"},
            },
        },
    )


def test_rewrite_without_workflow_preserves_existing_workflow():
    from app.lib.agent.builtin_tools import handle_save_view
    from app.lib.files import views as views_lib

    _seed_workflow_view("daily")

    # The scheduled run rewrites the view in place, omitting the workflow block.
    result = asyncio.run(
        handle_save_view(
            {
                "slug": "daily",
                "view": {
                    "schema_version": 1,
                    "title": "Daily market summary",
                    "blocks": [
                        {"kind": "markdown", "content": "today's wrap"},
                        {"kind": "markdown", "content": "movers"},
                    ],
                },
            },
            _ctx(),
        )
    )

    assert not result.is_error, result.error
    saved = views_lib.load_strict("daily")
    assert saved.workflow is not None, "workflow was destroyed by the content rewrite"
    assert saved.workflow["schedule"] == {
        "type": "recurring",
        "freq": "daily",
        "time": "16:05",
    }
    assert saved.workflow["prompt"] == "Rewrite me daily."
    # …and the fresh content landed.
    assert len(saved.blocks) == 2


def test_explicit_workflow_in_payload_still_wins():
    from app.lib.agent.builtin_tools import handle_save_view
    from app.lib.files import views as views_lib

    _seed_workflow_view("daily")

    new_wf = {
        "prompt": "New instructions.",
        "schedule": {
            "type": "recurring",
            "freq": "weekly",
            "day_of_week": "mon",
            "time": "09:00",
        },
    }
    result = asyncio.run(
        handle_save_view(
            {
                "slug": "daily",
                "view": {
                    "schema_version": 1,
                    "title": "Daily",
                    "blocks": [{"kind": "markdown", "content": "x"}],
                    "workflow": new_wf,
                },
            },
            _ctx(),
        )
    )

    assert not result.is_error, result.error
    saved = views_lib.load_strict("daily")
    assert saved.workflow["prompt"] == "New instructions."
    assert saved.workflow["schedule"]["freq"] == "weekly"

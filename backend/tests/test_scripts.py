"""Tests for persistent agent scripts (issue #91, epic #89, Phase 2).

Scripts persist under ``~/.nirvana/scripts/<slug>/`` with a manifest recording
the AST-derived tier. They re-run on demand or on schedule, re-validating the
tier every run so a saved script can't silently gain capabilities.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp dir for each test."""
    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()
    yield tmp_path


# ---------------------------------------------------------------------------
# Manifest round-trip
# ---------------------------------------------------------------------------


def test_save_and_get_script_round_trip():
    from app.lib.agent import scripts

    m = scripts.save_script("momentum", "print('hi')", description="Momentum screen")
    assert m.slug == "momentum"
    assert m.tier == "A"

    got = scripts.get_script("momentum")
    assert got is not None
    assert got.code == "print('hi')"
    assert got.description == "Momentum screen"


def test_save_script_records_ast_tier_b_for_network():
    from app.lib.agent import scripts

    m = scripts.save_script("fetch", "import requests", description="fetch data")
    assert m.tier == "B"
    assert "network" in m.capabilities


def test_list_scripts_returns_all_saved():
    from app.lib.agent import scripts

    scripts.save_script("a", "print(1)", description="A")
    scripts.save_script("b", "print(2)", description="B")
    slugs = {s.slug for s in scripts.list_scripts()}
    assert slugs == {"a", "b"}


def test_get_missing_script_is_none():
    from app.lib.agent import scripts

    assert scripts.get_script("nope") is None


def test_invalid_slug_rejected():
    from app.lib.agent import scripts
    from app.lib.files.base import SlugError

    with pytest.raises(SlugError):
        scripts.save_script("Bad Slug!", "print(1)", description="x")


# ---------------------------------------------------------------------------
# Tier re-validation on edit
# ---------------------------------------------------------------------------


def test_editing_script_reclassifies_tier():
    from app.lib.agent import scripts

    scripts.save_script("s", "print(1)", description="x")
    assert scripts.get_script("s").tier == "A"

    scripts.save_script("s", "import socket", description="x")  # edit
    reloaded = scripts.get_script("s")
    assert reloaded.tier == "B"
    assert "network" in reloaded.capabilities


def test_classify_script_reflects_current_code():
    from app.lib.agent import scripts

    scripts.save_script("s", "import socket", description="x")
    c = scripts.classify_script("s")
    assert c.tier == "B"
    assert c.classification.value  # WRITE


# ---------------------------------------------------------------------------
# run_script — same shape as execute_python
# ---------------------------------------------------------------------------


def test_run_script_returns_stdout_and_artifacts():
    from app.lib.agent import scripts

    scripts.save_script(
        "s",
        "print('ran'); open('out.csv', 'w').write('a,b\\n1,2\\n')",
        description="x",
    )
    result = scripts.run_script("s")
    assert "ran" in result.stdout
    assert result.exit_code == 0
    assert [a["name"] for a in result.artifacts] == ["out.csv"]


def test_run_script_injects_params():
    from app.lib.agent import scripts

    scripts.save_script("s", "print(params['symbol'])", description="x")
    result = scripts.run_script("s", params={"symbol": "AAPL"})
    assert "AAPL" in result.stdout


def test_run_script_stamps_last_run():
    from app.lib.agent import scripts

    scripts.save_script("s", "print(1)", description="x")
    assert scripts.get_script("s").last_run is None
    scripts.run_script("s")
    assert scripts.get_script("s").last_run is not None


def test_run_missing_script_raises():
    from app.lib.agent import scripts

    with pytest.raises(FileNotFoundError):
        scripts.run_script("nope")


# ---------------------------------------------------------------------------
# Scheduled runs
# ---------------------------------------------------------------------------


def test_run_due_scripts_runs_scheduled_and_stamps():
    from app.lib.agent import scripts

    scripts.save_script(
        "s", "print(1)", description="x", schedule={"interval_minutes": 60}
    )
    ran = scripts.run_due_scripts()
    assert "s" in ran
    assert scripts.get_script("s").last_run is not None


def test_run_due_scripts_skips_unscheduled():
    from app.lib.agent import scripts

    scripts.save_script("s", "print(1)", description="x")  # no schedule
    assert scripts.run_due_scripts() == []


def test_run_due_scripts_respects_interval():
    from app.lib.agent import scripts

    scripts.save_script(
        "s", "print(1)", description="x", schedule={"interval_minutes": 60}
    )
    # First tick: due (never run) → runs and stamps last_run.
    assert scripts.run_due_scripts() == ["s"]
    # Second tick immediately after: not yet due.
    assert scripts.run_due_scripts() == []
    # A tick 61 minutes later: due again.
    later = datetime.now(timezone.utc) + timedelta(minutes=61)
    assert scripts.run_due_scripts(now=later) == ["s"]


# ---------------------------------------------------------------------------
# Tools + scheduler wiring
# ---------------------------------------------------------------------------


def _ctx():
    from app.lib.agent.tool_protocol import ToolContext

    return ToolContext(db=None, user_id=1, conversation_id=1)


def test_script_tools_registered_and_classified():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tool_protocol import ToolClassification

    reg = build_builtin_registry()
    assert reg.get("save_script") is not None
    assert reg.get("list_scripts") is not None
    assert reg.get("run_script") is not None
    assert reg.get("save_script").classification == ToolClassification.WRITE
    assert reg.get("list_scripts").classification == ToolClassification.READ
    # run_script inherits the saved script's tier at call time.
    assert reg.get("run_script").dynamic_classification is not None


@pytest.mark.asyncio
async def test_save_script_handler_persists():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent import scripts

    reg = build_builtin_registry()
    result = await reg.get("save_script").handler(
        {"slug": "screen", "code": "print(1)", "description": "A screen"}, _ctx()
    )
    assert not result.is_error
    assert scripts.get_script("screen").description == "A screen"


@pytest.mark.asyncio
async def test_run_script_handler_returns_stdout_and_artifacts():
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent import scripts

    scripts.save_script(
        "screen", "print('hello'); open('r.csv','w').write('a\\n1\\n')", description="x"
    )
    reg = build_builtin_registry()
    result = await reg.get("run_script").handler({"slug": "screen"}, _ctx())
    assert not result.is_error
    assert "hello" in result.output["stdout"]
    assert result.output["artifacts"][0]["name"] == "r.csv"


def test_run_script_dynamic_classification_tracks_current_code():
    from app.lib.agent.code_execution import ToolClassification
    from app.lib.agent.scripts import classify_run_script_input
    from app.lib.agent import scripts

    scripts.save_script("s", "print(1)", description="x")
    assert classify_run_script_input({"slug": "s"}) == ToolClassification.READ

    scripts.save_script("s", "import socket", description="x")
    assert classify_run_script_input({"slug": "s"}) == ToolClassification.WRITE


def test_scheduled_scripts_job_registered():
    from app.lib.scheduler import scheduler

    assert scheduler.get_job("run_scheduled_scripts") is not None

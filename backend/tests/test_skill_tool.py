"""Phase 4 — `skill(slug)` tool reads from `~/.nirvana/skills/<slug>/SKILL.md`.

The handler is the bridge between the agent loop and the file-backed skill
catalog. It must:

- Load the SKILL.md body via `app.lib.files.skills.get_skill(slug)`.
- Return the markdown body verbatim as the tool result (no rewriting,
  no execution — the body IS the prompt the model will follow).
- Return a structured error for missing/invalid slugs so the model can
  recover rather than crash the turn.
- Work without a DB-backed `skill_manager` on the ToolContext — file
  loaders are independent of the DB layer.
"""
from __future__ import annotations

import asyncio

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh tmp dir and reset skill loader caches."""
    monkeypatch.setenv("HOME", str(tmp_path))
    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import skills as skills_mod

    skills_mod._cache.clear()
    skills_mod._cache_loaded = False
    skills_mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


@pytest.fixture
def ctx():
    """Minimal ToolContext — no DB, no skill_manager."""
    from app.lib.agent.tool_protocol import ToolContext

    return ToolContext(db=None, user_id=1, conversation_id=None, skill_manager=None)


def _run(coro):
    # `asyncio.get_event_loop()` no longer auto-creates a loop in the main
    # thread on Python 3.14+; `asyncio.run` makes a fresh one each call.
    return asyncio.run(coro)


def test_skill_returns_body_verbatim(ctx):
    """Handler must return exactly the body that the loader exposes — no
    rewriting, no truncation, no decoration."""
    from app.lib.agent.builtin_tools import handle_skill
    from app.lib.files import skills as skills_mod

    body = (
        "## Research workflow\n\n"
        "1. Call `get_quote(symbol)` for the requested ticker.\n"
        "2. Pull 6-month history with `get_price_history`.\n"
        "3. Summarize with cited numbers."
    )
    saved = skills_mod.save_skill(
        slug="research-stock",
        meta={"name": "Research Stock", "description": "Deep single-stock review"},
        body=body,
    )

    result = _run(handle_skill({"skill": "research-stock"}, ctx))

    assert not result.is_error
    # Verbatim w.r.t. the on-disk body — same string the loader returns.
    assert result.output == saved.body
    # Sanity check: every original line survives the round trip.
    for line in body.splitlines():
        assert line in result.output


def test_skill_missing_slug_returns_structured_error(ctx):
    from app.lib.agent.builtin_tools import handle_skill

    result = _run(handle_skill({"skill": "no-such-skill"}, ctx))

    assert result.is_error
    assert "no-such-skill" in result.error


def test_skill_invalid_slug_returns_structured_error(ctx):
    from app.lib.agent.builtin_tools import handle_skill

    # Slug validator rejects path traversal — must not raise into the harness.
    result = _run(handle_skill({"skill": "../etc/passwd"}, ctx))

    assert result.is_error


def test_skill_empty_slug_returns_structured_error(ctx):
    from app.lib.agent.builtin_tools import handle_skill

    result = _run(handle_skill({"skill": ""}, ctx))

    assert result.is_error


def test_skill_picks_up_file_edits(ctx):
    """Live composition: editing the SKILL.md body propagates to next call."""
    from app.lib.agent.builtin_tools import handle_skill
    from app.lib.files import skills as skills_mod

    s1 = skills_mod.save_skill(
        slug="quick-quote",
        meta={"name": "Quick", "description": "Quick lookup"},
        body="V1 body",
    )
    first = _run(handle_skill({"skill": "quick-quote"}, ctx))
    assert first.output == s1.body
    assert "V1 body" in first.output

    s2 = skills_mod.save_skill(
        slug="quick-quote",
        meta={"name": "Quick", "description": "Quick lookup"},
        body="V2 body",
    )
    second = _run(handle_skill({"skill": "quick-quote"}, ctx))
    assert second.output == s2.body
    assert "V2 body" in second.output
    assert "V1 body" not in second.output


def test_skill_does_not_require_skill_manager(ctx):
    """File-backed loader must not depend on the DB-backed SkillManager."""
    from app.lib.agent.builtin_tools import handle_skill
    from app.lib.files import skills as skills_mod

    saved = skills_mod.save_skill(
        slug="bear-case",
        meta={"name": "Bear Case", "description": "Structured bear case"},
        body="Bear case body",
    )

    # ctx.skill_manager is None — must still succeed
    assert ctx.skill_manager is None
    result = _run(handle_skill({"skill": "bear-case"}, ctx))
    assert not result.is_error
    assert result.output == saved.body

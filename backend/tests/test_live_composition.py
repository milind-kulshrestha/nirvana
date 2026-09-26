"""Phase 4 — live composition: harness reads conversation row + files per turn.

The new entry point is ``compose_system_prompt`` in ``app.lib.agent.harness``.
It takes a Conversation row and the user's memory facts, reads files from
``~/.nirvana/{agents,skills,custom-instructions}/`` *fresh*, and returns the
fully-assembled prompt.

Tests below cover the agent-bound branch. Agent-less branch lives in
test_agentless_path.py.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana and reset every file-loader cache."""
    monkeypatch.setenv("HOME", str(tmp_path))
    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import agents, instructions, mcp_servers, skills

    for mod in (agents, instructions, mcp_servers, skills):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


def _conv(**overrides):
    """Minimal conversation stand-in — only the cols compose_system_prompt reads."""
    defaults = {
        "id": 1,
        "agent_slug": None,
        "skill_slugs": None,
        "custom_instruction_slugs": None,
        "mcp_server_slugs": None,
        "model": None,
        "session_memory": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _seed_agent(slug, body, *, model=None, default_skills=None):
    from app.lib.files import agents

    meta = {"name": slug.title(), "description": f"{slug} agent"}
    if model:
        meta["model"] = model
    if default_skills:
        meta["default_skills"] = default_skills
    return agents.save_agent(slug=slug, meta=meta, body=body)


def _seed_skill(slug, body, description="A skill"):
    from app.lib.files import skills

    return skills.save_skill(slug=slug, meta={"name": slug, "description": description}, body=body)


def _seed_instruction(slug, body):
    from app.lib.files import instructions

    return instructions.save_instruction(
        slug=slug, meta={"name": slug, "description": f"{slug} CI"}, body=body
    )


class TestAgentBoundPrompt:
    def test_includes_agent_body(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("macro-strategist", "You are a macro strategist.")
        prompt = compose_system_prompt(
            conversation=_conv(agent_slug="macro-strategist"),
            memory_facts=[],
        )
        assert "You are a macro strategist." in prompt

    def test_includes_framework_system_layer(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("x", "Body.")
        prompt = compose_system_prompt(
            conversation=_conv(agent_slug="x"),
            memory_facts=[],
        )
        # Framework layer ships tool docs — they must be present in every
        # agent-bound prompt so tools remain visible.
        assert "Tool Usage Policy" in prompt

    def test_skill_catalog_filtered_by_skill_slugs(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_skill("research-stock", "...", description="Deep stock research")
        _seed_skill("yield-curve-read", "...", description="UST curve read")
        _seed_skill("not-enabled", "...", description="Should NOT appear")

        _seed_agent("a", "Body.")
        prompt = compose_system_prompt(
            conversation=_conv(
                agent_slug="a",
                skill_slugs=["research-stock", "yield-curve-read"],
            ),
            memory_facts=[],
        )
        assert "Deep stock research" in prompt
        assert "UST curve read" in prompt
        assert "Should NOT appear" not in prompt

    def test_missing_skill_slug_drops_silently(self):
        """Plan: 'Skill / MCP / instruction slug references missing file → drop
        from the live catalog; no badge needed.'"""
        from app.lib.agent.harness import compose_system_prompt

        _seed_skill("present", "...", description="Present skill")
        _seed_agent("a", "Body.")

        prompt = compose_system_prompt(
            conversation=_conv(
                agent_slug="a",
                skill_slugs=["present", "missing-skill"],
            ),
            memory_facts=[],
        )
        assert "Present skill" in prompt
        # No error, no mention of the missing slug as a stub
        assert "missing-skill" not in prompt

    def test_custom_instruction_bodies_in_session_layer(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("a", "Body.")
        _seed_instruction("cite-sec", "Always cite the relevant SEC filing.")
        _seed_instruction("terse-mode", "Reply in 3 sentences or fewer.")

        prompt = compose_system_prompt(
            conversation=_conv(
                agent_slug="a",
                custom_instruction_slugs=["cite-sec", "terse-mode"],
            ),
            memory_facts=[],
        )
        assert "Always cite the relevant SEC filing." in prompt
        assert "Reply in 3 sentences or fewer." in prompt

    def test_memory_facts_in_user_layer(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("a", "Body.")
        prompt = compose_system_prompt(
            conversation=_conv(agent_slug="a"),
            memory_facts=[{"type": "preference", "content": "Prefers tech sector"}],
        )
        assert "Prefers tech sector" in prompt

    def test_layer_order_system_persona_user_session(self):
        """Layered cache discipline: framework first, then persona, then user,
        then session-scoped content. Order matters for prompt caching."""
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("a", "AGENT_BODY_MARKER")
        _seed_instruction("ci-1", "CI_BODY_MARKER")
        prompt = compose_system_prompt(
            conversation=_conv(
                agent_slug="a",
                custom_instruction_slugs=["ci-1"],
            ),
            memory_facts=[{"type": "preference", "content": "MEMORY_FACT_MARKER"}],
        )

        sys_idx = prompt.index("Tool Usage Policy")
        persona_idx = prompt.index("AGENT_BODY_MARKER")
        user_idx = prompt.index("MEMORY_FACT_MARKER")
        session_idx = prompt.index("CI_BODY_MARKER")
        assert sys_idx < persona_idx < user_idx < session_idx


class TestFileEditsPropagate:
    def test_agent_body_edit_changes_next_compose(self):
        """Live composition: re-saving the agent file must change the next
        compose_system_prompt call without restart or cache flush."""
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("foo", "VERSION_ONE")
        first = compose_system_prompt(
            conversation=_conv(agent_slug="foo"), memory_facts=[]
        )
        assert "VERSION_ONE" in first
        assert "VERSION_TWO" not in first

        _seed_agent("foo", "VERSION_TWO")
        second = compose_system_prompt(
            conversation=_conv(agent_slug="foo"), memory_facts=[]
        )
        assert "VERSION_TWO" in second
        assert "VERSION_ONE" not in second

    def test_switching_agent_slug_loads_new_agent(self):
        from app.lib.agent.harness import compose_system_prompt

        _seed_agent("bull", "BULLISH_BODY")
        _seed_agent("bear", "BEARISH_BODY")

        bull_prompt = compose_system_prompt(
            conversation=_conv(agent_slug="bull"), memory_facts=[]
        )
        bear_prompt = compose_system_prompt(
            conversation=_conv(agent_slug="bear"), memory_facts=[]
        )
        assert "BULLISH_BODY" in bull_prompt and "BEARISH_BODY" not in bull_prompt
        assert "BEARISH_BODY" in bear_prompt and "BULLISH_BODY" not in bear_prompt

    def test_missing_agent_slug_falls_back_to_agentless(self):
        """If the conversation references a deleted agent, do not crash —
        compose the agent-less prompt and let the user re-pick."""
        from app.lib.agent.harness import compose_system_prompt

        prompt = compose_system_prompt(
            conversation=_conv(agent_slug="never-existed"),
            memory_facts=[],
        )
        # Framework layer present, no persona body
        assert "Tool Usage Policy" in prompt


class TestModelResolution:
    def test_conversation_model_wins(self):
        from app.lib.agent.harness import resolve_model
        from app.lib.agent.models import get_model_ids

        # Pick two distinct ids from the registry so the override is observable.
        ids = list(get_model_ids())
        assert len(ids) >= 2, "test assumes at least two registered models"
        agent_model, conv_model = ids[0], ids[1]

        _seed_agent("a", "Body", model=agent_model)
        conv = _conv(agent_slug="a", model=conv_model)
        assert resolve_model(conv) == conv_model

    def test_agent_model_used_when_conversation_blank(self):
        from app.lib.agent.harness import resolve_model
        from app.lib.agent.models import get_model_ids

        # Pick a model id known to the model registry so it survives validation.
        valid = next(iter(get_model_ids()))
        _seed_agent("a", "Body", model=valid)
        conv = _conv(agent_slug="a", model=None)
        assert resolve_model(conv) == valid

    def test_default_model_when_both_blank(self):
        from app.lib.agent.harness import resolve_model
        from app.lib.agent.models import DEFAULT_MODEL

        _seed_agent("a", "Body")  # no model
        conv = _conv(agent_slug="a")
        assert resolve_model(conv) == DEFAULT_MODEL

    def test_silent_fallback_when_model_unknown(self):
        from app.lib.agent.harness import resolve_model
        from app.lib.agent.models import DEFAULT_MODEL

        conv = _conv(model="some/model-not-in-registry")
        assert resolve_model(conv) == DEFAULT_MODEL

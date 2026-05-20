"""Phase 4 — agent-less prompt path.

When ``conversation.agent_slug`` is null (legacy threads, or users who want a
plain LLM with no persona), ``compose_system_prompt`` must build the four-tier
fallback prompt: ``system → user → session → turn`` — skipping persona entirely.
No skill catalog injected; internal tools still resolve via the registry.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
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


def test_no_agent_means_no_persona_layer():
    from app.lib.agent.harness import compose_system_prompt

    prompt = compose_system_prompt(
        conversation=_conv(agent_slug=None),
        memory_facts=[],
    )
    assert "Tool Usage Policy" in prompt  # framework layer present
    assert "Available Skills" not in prompt  # no skill catalog
    # Persona-layer marker text should never appear without an agent.
    assert "## Custom Instructions" not in prompt


def test_no_agent_skips_skill_catalog_even_if_skill_slugs_set():
    """skill_slugs on a conversation are inert without an agent — the catalog
    lives in the persona layer and the persona layer is skipped."""
    from app.lib.agent.harness import compose_system_prompt
    from app.lib.files import skills

    skills.save_skill(
        slug="research-stock",
        meta={"name": "RS", "description": "Should NOT appear when agent-less"},
        body="...",
    )
    prompt = compose_system_prompt(
        conversation=_conv(agent_slug=None, skill_slugs=["research-stock"]),
        memory_facts=[],
    )
    assert "Should NOT appear when agent-less" not in prompt
    assert "Available Skills" not in prompt


def test_agentless_path_still_renders_memory_facts():
    """User layer is below persona — agent-less means no persona, but the
    user layer (memory facts) still belongs in the prompt."""
    from app.lib.agent.harness import compose_system_prompt

    prompt = compose_system_prompt(
        conversation=_conv(agent_slug=None),
        memory_facts=[{"type": "preference", "content": "MEMORY_FACT_MARKER"}],
    )
    assert "MEMORY_FACT_MARKER" in prompt


def test_agentless_path_still_renders_custom_instructions():
    """Custom instructions live in the session layer — orthogonal to persona,
    so they apply even without an agent."""
    from app.lib.agent.harness import compose_system_prompt
    from app.lib.files import instructions

    instructions.save_instruction(
        slug="terse-mode",
        meta={"name": "Terse", "description": "Brief"},
        body="CI_BODY_MARKER",
    )
    prompt = compose_system_prompt(
        conversation=_conv(agent_slug=None, custom_instruction_slugs=["terse-mode"]),
        memory_facts=[],
    )
    assert "CI_BODY_MARKER" in prompt


def test_agentless_layer_order_system_user_session():
    from app.lib.agent.harness import compose_system_prompt
    from app.lib.files import instructions

    instructions.save_instruction(
        slug="x",
        meta={"name": "X", "description": "x"},
        body="CI_BODY_MARKER",
    )
    prompt = compose_system_prompt(
        conversation=_conv(agent_slug=None, custom_instruction_slugs=["x"]),
        memory_facts=[{"type": "preference", "content": "MEMORY_FACT_MARKER"}],
    )
    sys_idx = prompt.index("Tool Usage Policy")
    user_idx = prompt.index("MEMORY_FACT_MARKER")
    session_idx = prompt.index("CI_BODY_MARKER")
    assert sys_idx < user_idx < session_idx


def test_no_conversation_at_all():
    """The constructor path used by existing tests passes conversation=None.
    Must compose a sane system + session prompt (no DB row to read)."""
    from app.lib.agent.harness import compose_system_prompt

    prompt = compose_system_prompt(conversation=None, memory_facts=[])
    assert "Tool Usage Policy" in prompt

"""Phase 4 — persona_layer + user_layer additions to prompts.py.

These layers carve out two new cache breakpoints in the prompt prefix:

    system_layer        ← framework (stable across all users/threads)
    persona_layer       ← per-agent identity (stable until agent file edit)
    user_layer          ← per-user identity (stable across one user's threads)
    session_layer       ← per-conversation churn
    turn_layer          ← ephemeral

Tests here only cover persona_layer + user_layer. session_layer reshape lives
in test_session_layer.py.
"""
from __future__ import annotations

import pytest


class TestPersonaLayer:
    def test_contains_agent_body(self):
        from app.lib.agent.prompts import persona_layer

        body = "You are Macro Strategist — top-down lens on rates, FX, equities."
        prompt = persona_layer(agent_body=body, skill_catalog=[])
        assert "Macro Strategist" in prompt
        assert "top-down lens" in prompt

    def test_contains_skill_catalog_when_provided(self):
        from app.lib.agent.prompts import persona_layer

        catalog = [
            {"slug": "yield-curve-read", "description": "Interpret the UST curve."},
            {"slug": "bear-case", "description": "Build a structured bear case."},
        ]
        prompt = persona_layer(agent_body="You are X.", skill_catalog=catalog)
        assert "yield-curve-read" in prompt
        assert "Interpret the UST curve." in prompt
        assert "bear-case" in prompt

    def test_empty_catalog_omits_skills_section(self):
        from app.lib.agent.prompts import persona_layer

        prompt = persona_layer(agent_body="body", skill_catalog=[])
        assert "Available Skills" not in prompt

    def test_stable_across_calls(self):
        """Cache-breakpoint precondition: same inputs → identical output."""
        from app.lib.agent.prompts import persona_layer

        body = "You are Foo."
        catalog = [{"slug": "x", "description": "y"}]
        assert persona_layer(body, catalog) == persona_layer(body, catalog)

    def test_no_date_leak(self):
        """Persona is stable across days; the date belongs in session_layer."""
        from app.lib.agent.prompts import persona_layer

        prompt = persona_layer("body", [])
        assert "Current date" not in prompt

    def test_no_memory_facts(self):
        """Persona is per-agent, not per-user; memory facts belong in user_layer."""
        from app.lib.agent.prompts import persona_layer

        prompt = persona_layer("body", [])
        assert "Remembered Facts" not in prompt


class TestUserLayer:
    def test_empty_without_facts(self):
        from app.lib.agent.prompts import user_layer

        prompt = user_layer(memory_facts=None)
        assert prompt == ""

    def test_empty_with_empty_list(self):
        from app.lib.agent.prompts import user_layer

        prompt = user_layer(memory_facts=[])
        assert prompt == ""

    def test_contains_fact_content(self):
        from app.lib.agent.prompts import user_layer

        facts = [
            {"type": "preference", "content": "Prefers low-fee ETFs"},
            {"type": "risk_tolerance", "content": "Conservative, 60/40 baseline"},
        ]
        prompt = user_layer(memory_facts=facts)
        assert "Prefers low-fee ETFs" in prompt
        assert "Conservative, 60/40 baseline" in prompt

    def test_fact_type_rendered(self):
        from app.lib.agent.prompts import user_layer

        facts = [{"type": "portfolio", "content": "Owns AAPL, MSFT"}]
        prompt = user_layer(memory_facts=facts)
        assert "portfolio" in prompt
        assert "Owns AAPL, MSFT" in prompt

    def test_stable_across_calls(self):
        """Cache-breakpoint precondition: same inputs → identical output."""
        from app.lib.agent.prompts import user_layer

        facts = [{"type": "preference", "content": "x"}]
        assert user_layer(facts) == user_layer(facts)

    def test_no_date_leak(self):
        """User layer should be stable across days."""
        from app.lib.agent.prompts import user_layer

        prompt = user_layer([{"type": "preference", "content": "x"}])
        assert "Current date" not in prompt


class TestLayerSeparation:
    """The five-tier model relies on each layer being independently stable."""

    def test_persona_does_not_include_user_memory(self):
        from app.lib.agent.prompts import persona_layer

        prompt = persona_layer("body", [])
        # Any string that smells like user memory section should be absent.
        assert "Remembered Facts" not in prompt
        assert "user" not in prompt.lower() or "user" in "body"  # body may say "user"

    def test_user_does_not_include_skill_catalog(self):
        from app.lib.agent.prompts import user_layer

        prompt = user_layer([{"type": "preference", "content": "x"}])
        assert "Available Skills" not in prompt

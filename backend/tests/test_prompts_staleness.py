"""Tests for staleness rule in system prompt."""
from app.lib.agent.prompts import build_system_prompt


class TestStalenessRule:
    def test_system_prompt_contains_staleness_rule(self):
        prompt = build_system_prompt()
        assert "is_stale" in prompt
        assert "meta" in prompt

    def test_staleness_rule_mentions_confirmation(self):
        """Prompt should instruct agent to confirm with user before acting on stale data."""
        prompt = build_system_prompt()
        assert "stale" in prompt.lower()
        assert "confirm" in prompt.lower() or "warn" in prompt.lower()

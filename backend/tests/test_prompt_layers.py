"""Tests for layered prompt architecture (F-M3)."""

import pytest

from app.lib.agent.prompts import (
    system_layer,
    session_layer,
    turn_layer,
    build_system_prompt,
)


class TestSystemLayer:
    def test_contains_tool_descriptions(self):
        prompt = system_layer()
        assert "stocks" in prompt  # composite folds the single-symbol tools (#220)
        assert "watchlist" in prompt  # composite tool (epic #217)

    def test_contains_policies(self):
        prompt = system_layer()
        assert "Tool Usage Policy" in prompt
        assert "Data Freshness" in prompt

    def test_stable_across_calls(self):
        """System layer should return identical content on repeated calls."""
        a = system_layer()
        b = system_layer()
        assert a == b

    def test_no_memory_facts(self):
        """System layer must NOT contain user-specific memory."""
        prompt = system_layer()
        assert "Remembered Facts" not in prompt

    def test_no_date(self):
        """Date is session-scoped, not system-scoped."""
        prompt = system_layer()
        assert "Current date" not in prompt


class TestSessionLayer:
    def test_contains_date(self):
        prompt = session_layer()
        assert "Current date" in prompt

    def test_contains_memory_when_provided(self):
        facts = [{"type": "preference", "content": "Prefers tech stocks"}]
        prompt = session_layer(memory_facts=facts)
        assert "Prefers tech stocks" in prompt

    def test_empty_without_memory(self):
        prompt = session_layer()
        assert "Remembered Facts" not in prompt

    def test_contains_skills_when_provided(self):
        skills = [{"name": "research", "description": "Deep research"}]
        prompt = session_layer(available_skills=skills)
        assert "research" in prompt

    def test_contains_session_summary_when_provided(self):
        prompt = session_layer(session_summary="User asked about AAPL earnings")
        assert "AAPL earnings" in prompt


class TestTurnLayer:
    def test_empty_by_default(self):
        prompt = turn_layer()
        assert prompt == ""

    def test_contains_context_notes(self):
        prompt = turn_layer(context_notes="Stale data warning for TSLA")
        assert "TSLA" in prompt


class TestBuildSystemPromptBackcompat:
    def test_build_system_prompt_still_works(self):
        """build_system_prompt must still return a complete prompt for backward compat."""
        prompt = build_system_prompt()
        assert "stocks" in prompt
        assert "Tool Usage Policy" in prompt

    def test_build_system_prompt_includes_memory(self):
        facts = [{"type": "preference", "content": "Likes dividends"}]
        prompt = build_system_prompt(memory_facts=facts)
        assert "Likes dividends" in prompt

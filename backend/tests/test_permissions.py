"""Tests for the typed permission pipeline (Decision union + resolve)."""

import pytest

from app.lib.agent.permissions import Allow, Ask, Deny, resolve
from app.lib.agent.tool_protocol import Tool, ToolClassification


def _make_tool(name: str, classification: ToolClassification) -> Tool:
    """Helper to build a minimal Tool for testing."""
    return Tool(
        name=name,
        description=f"test {name}",
        input_schema={"type": "object", "properties": {}},
        classification=classification,
        handler=None,  # not called in permission tests
    )


# ── Decision type tests ─────────────────────────────────────────────


class TestDecisionTypes:
    def test_allow_carries_source(self):
        d = Allow(source="config")
        assert d.is_allowed is True
        assert d.source == "config"

    def test_deny_carries_message(self):
        d = Deny(source="config", message="blocked by policy")
        assert d.is_allowed is False
        assert d.message == "blocked by policy"

    def test_ask_is_not_allowed(self):
        d = Ask(source="classification")
        assert d.is_allowed is False
        assert d.source == "classification"


# ── resolve() with empty config ─────────────────────────────────────


class TestResolveDefaults:
    EMPTY_CONFIG: dict = {}

    def test_read_tool_allowed(self):
        tool = _make_tool("get_quote", ToolClassification.READ)
        decision = resolve(tool, {}, config=self.EMPTY_CONFIG)
        assert isinstance(decision, Allow)

    def test_write_tool_asks(self):
        tool = _make_tool("add_to_watchlist", ToolClassification.WRITE)
        decision = resolve(tool, {}, config=self.EMPTY_CONFIG)
        assert isinstance(decision, Ask)

    def test_destructive_tool_asks(self):
        tool = _make_tool("delete_watchlist", ToolClassification.DESTRUCTIVE)
        decision = resolve(tool, {}, config=self.EMPTY_CONFIG)
        assert isinstance(decision, Ask)

    def test_propose_action_allowed(self):
        tool = _make_tool("propose_action", ToolClassification.WRITE)
        decision = resolve(tool, {}, config=self.EMPTY_CONFIG)
        assert isinstance(decision, Allow)


# ── resolve() with config rules ──────────────────────────────────────


class TestConfigRules:
    def test_config_allow_overrides_write(self):
        tool = _make_tool("add_to_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": ["add_to_watchlist"], "deny": []}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Allow)
        assert "config" in decision.source

    def test_config_deny_overrides_read(self):
        tool = _make_tool("get_quote", ToolClassification.READ)
        config = {"permissions": {"allow": [], "deny": ["get_quote"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)
        assert "config" in decision.source

    def test_deny_wins_over_allow(self):
        tool = _make_tool("add_to_watchlist", ToolClassification.WRITE)
        config = {
            "permissions": {
                "allow": ["add_to_watchlist"],
                "deny": ["add_to_watchlist"],
            }
        }
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)

    def test_wildcard_deny(self):
        tool = _make_tool("delete_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": [], "deny": ["delete_*"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)

    def test_wildcard_allow(self):
        tool = _make_tool("add_to_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": ["add_*"], "deny": []}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Allow)

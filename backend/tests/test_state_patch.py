"""Tests for StatePatch data contract (F-H2)."""
import pytest

from app.lib.agent.state_patch import StatePatch, PatchOp


class TestStatePatch:
    def test_create_add_patch(self):
        patch = StatePatch(
            op=PatchOp.ADD,
            entity="watchlist_item",
            payload={"watchlist_id": 1, "symbol": "AAPL"},
        )
        assert patch.op == PatchOp.ADD
        assert patch.entity == "watchlist_item"
        assert patch.payload["symbol"] == "AAPL"
        assert patch.before is None

    def test_create_remove_patch(self):
        patch = StatePatch(
            op=PatchOp.REMOVE,
            entity="watchlist_item",
            before={"watchlist_id": 1, "symbol": "AAPL"},
        )
        assert patch.op == PatchOp.REMOVE
        assert patch.before["symbol"] == "AAPL"

    def test_create_update_patch(self):
        patch = StatePatch(
            op=PatchOp.UPDATE,
            entity="watchlist",
            before={"name": "Old"},
            payload={"name": "New"},
        )
        assert patch.op == PatchOp.UPDATE

    def test_to_log_dict(self):
        patch = StatePatch(
            op=PatchOp.ADD,
            entity="watchlist_item",
            payload={"symbol": "AAPL"},
            before=None,
        )
        d = patch.to_log_dict()
        assert d["op"] == "add"
        assert d["entity"] == "watchlist_item"
        assert d["after"] == {"symbol": "AAPL"}
        assert d["before"] is None


class TestToolResultWithPatch:
    def test_tool_result_has_state_patch(self):
        from app.lib.agent.tool_protocol import ToolResult
        patch = StatePatch(op=PatchOp.ADD, entity="watchlist_item", payload={"symbol": "AAPL"})
        result = ToolResult(output={"ok": True}, state_patch=patch)
        assert result.state_patch is not None
        assert result.state_patch.op == PatchOp.ADD

    def test_tool_result_patch_defaults_to_none(self):
        from app.lib.agent.tool_protocol import ToolResult
        result = ToolResult(output={"ok": True})
        assert result.state_patch is None

    def test_tool_result_str_ignores_patch(self):
        """Serialization should not include the patch — it's internal metadata."""
        from app.lib.agent.tool_protocol import ToolResult
        patch = StatePatch(op=PatchOp.ADD, entity="test", payload={"x": 1})
        result = ToolResult(output={"ok": True}, state_patch=patch)
        assert "state_patch" not in str(result)

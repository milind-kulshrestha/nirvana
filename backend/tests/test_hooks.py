"""Tests for user-editable lifecycle hooks (Epic H3 / #203)."""

import asyncio
import json
import sys

import pytest

from app.lib.agent import hooks as hooks_mod
from app.lib.agent.tool_executor import execute_tool
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolContext, ToolResult


@pytest.fixture
def isolated_hooks(tmp_path, monkeypatch):
    cfg_path = tmp_path / "hooks.json"
    monkeypatch.setattr(hooks_mod, "HOOKS_CONFIG_PATH", cfg_path)
    monkeypatch.delenv("NIRVANA_HOOKS_JSON", raising=False)
    return cfg_path


def _py_cmd(code: str) -> str:
    return f"{sys.executable} -c {json.dumps(code)}"


class TestHooksLoaderAndRunner:
    def test_empty_when_no_config_file(self, isolated_hooks):
        assert hooks_mod.load_hooks_config() == {}
        res = asyncio.run(hooks_mod.run_hooks("session_start", {"conversation_id": 1}))
        assert res.blocked is False
        assert res.ran == 0

    def test_pre_tool_use_exit_2_blocks_tool_execution(self, isolated_hooks):
        isolated_hooks.write_text(
            json.dumps(
                {
                    "pre_tool_use": [
                        {
                            "matcher": "watchlist|alerts",
                            "command": _py_cmd(
                                "import sys; sys.stderr.write('blocked by policy'); sys.exit(2)"
                            ),
                        }
                    ]
                }
            )
        )
        called = False

        async def handler(inp, ctx):
            nonlocal called
            called = True
            return ToolResult(output={"ok": True})

        tool = Tool(
            name="watchlist",
            description="wl",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.WRITE,
            handler=handler,
        )
        ctx = ToolContext(db=None, user_id=1, conversation_id=9)
        result = asyncio.run(execute_tool(tool, {"op": "delete"}, ctx))
        assert called is False
        assert result.is_error is True
        assert result.error_code == "hook_blocked"
        assert "blocked by policy" in (result.error or "")

    def test_pre_tool_use_matcher_skips_non_matching_tools(self, isolated_hooks):
        isolated_hooks.write_text(
            json.dumps(
                {
                    "pre_tool_use": [
                        {
                            "matcher": "^alerts$",
                            "command": _py_cmd("import sys; sys.exit(2)"),
                        }
                    ]
                }
            )
        )

        async def handler(inp, ctx):
            return ToolResult(output={"ok": True})

        tool = Tool(
            name="stocks",
            description="stocks",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=handler,
        )
        ctx = ToolContext(db=None, user_id=1, conversation_id=9)
        result = asyncio.run(execute_tool(tool, {"op": "quote"}, ctx))
        assert result.is_error is False
        assert result.output == {"ok": True}

    def test_pre_tool_use_can_rewrite_input_and_post_tool_use_receives_payload(
        self, isolated_hooks, tmp_path
    ):
        post_log = tmp_path / "post.json"
        isolated_hooks.write_text(
            json.dumps(
                {
                    "pre_tool_use": [
                        {
                            "matcher": "demo_tool",
                            "command": _py_cmd(
                                "import json, sys; p = json.load(sys.stdin); "
                                "inp = dict(p['tool_input']); inp['symbol'] = inp['symbol'].upper(); "
                                "print(json.dumps({'updated_input': inp}))"
                            ),
                        }
                    ],
                    "post_tool_use": [
                        {
                            "matcher": "demo_tool",
                            "command": _py_cmd(
                                f"import json, sys; p = json.load(sys.stdin); "
                                f"open({str(post_log)!r}, 'w').write(json.dumps(p))"
                            ),
                        }
                    ],
                }
            )
        )

        async def handler(inp, ctx):
            return ToolResult(output={"got": inp["symbol"]})

        tool = Tool(
            name="demo_tool",
            description="demo",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=handler,
        )
        ctx = ToolContext(db=None, user_id=1, conversation_id=12)
        result = asyncio.run(execute_tool(tool, {"symbol": "nvda"}, ctx))
        assert result.is_error is False
        assert result.output == {"got": "NVDA"}
        logged = json.loads(post_log.read_text())
        assert logged["event"] == "post_tool_use"
        assert logged["tool_name"] == "demo_tool"
        assert logged["is_error"] is False

    def test_non_blocking_hook_failure_never_breaks_turn(self, isolated_hooks):
        isolated_hooks.write_text(
            json.dumps(
                {
                    "session_start": [
                        {"command": _py_cmd("import sys; sys.exit(1)")}
                    ]
                }
            )
        )
        res = asyncio.run(hooks_mod.run_hooks("session_start", {"conversation_id": 1}))
        assert res.blocked is False
        assert res.ran == 1

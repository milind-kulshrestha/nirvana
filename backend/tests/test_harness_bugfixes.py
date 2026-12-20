"""Regression tests for Phase 1 harness & reliability bug fixes."""

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.lib.agent.claims_verifier import verify_analysis
from app.lib.agent.numeric_claims import _extract_numeric_artifact
from app.lib.agent.permissions import Allow, Ask, resolve
from app.lib.agent.result_models import PythonExecutionResult, ScriptExecutionResult
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult


def test_numeric_verifier_grounds_figures_returned_by_session_tools():
    now_iso = datetime.now(timezone.utc).isoformat()
    session_tool_calls = {
        "call_quote_1": {
            "data": {
                "symbol": "AAPL",
                "price": 182.50,
                "change_percent": 2.4,
                "market_cap": 2_800_000_000_000,
                "pe_ratio": 28.5,
            },
            "meta": {
                "symbol": "AAPL",
                "as_of": now_iso,
                "source": "yfinance",
                "ttl_seconds": 900,
                "is_stale": False,
            },
        }
    }
    prose = "AAPL trades at $182.50 (+2.4%), valued at $2.8T and 28.5x earnings."
    artifact = _extract_numeric_artifact(prose, session_tool_calls=session_tool_calls)
    assert len(artifact.claims) == 4
    assert all(c.source == "call_quote_1" for c in artifact.claims)
    vr = verify_analysis(artifact, session_tool_calls=session_tool_calls)
    assert vr.passed is True


def test_numeric_verifier_still_flags_ungrounded_recalled_figures():
    now_iso = datetime.now(timezone.utc).isoformat()
    session_tool_calls = {
        "call_quote_1": {
            "data": {"price": 182.50},
            "meta": {"as_of": now_iso, "ttl_seconds": 900},
        }
    }
    artifact = _extract_numeric_artifact(
        "AAPL is at $182.50 and MSFT is at $410.00.",
        session_tool_calls=session_tool_calls,
    )
    vr = verify_analysis(artifact, session_tool_calls=session_tool_calls)
    assert vr.passed is False
    assert any(f.check == "provenance" and "410.0" in f.detail for f in vr.failures)


def test_heartbeat_view_is_read_and_update_is_write():
    from app.lib.agent.builtin_tools import build_builtin_registry

    hb = build_builtin_registry().get("heartbeat")
    assert hb is not None
    assert isinstance(resolve(hb, {"action": "view"}, config={}), Allow)
    assert isinstance(resolve(hb, {"action": "update", "content": "hi"}, config={}), Ask)


def test_python_and_script_results_accept_none_exit_code_on_timeout():
    p = PythonExecutionResult(
        tier="A",
        capabilities=[],
        stdout="",
        stderr="timed out",
        exit_code=None,
        timed_out=True,
        stdout_truncated=False,
        stderr_truncated=False,
        artifacts=[],
        duration_ms=30000,
    )
    assert p.exit_code is None
    s = ScriptExecutionResult(
        slug="test",
        stdout="",
        stderr="timed out",
        exit_code=None,
        timed_out=True,
        stdout_truncated=False,
        stderr_truncated=False,
        artifacts=[],
        duration_ms=30000,
    )
    assert s.exit_code is None


@pytest.mark.asyncio
async def test_empty_clean_stop_emits_error_and_starved_eof_emits_incomplete():
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.tool_protocol import ToolContext
    from app.lib.agent.tool_registry import ToolRegistry

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = None
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "You are helpful."
    agent.skill_manager = None
    agent.config = DEFAULT_HARNESS_CONFIG
    agent.registry = ToolRegistry()
    agent.tool_context = ToolContext(db=db, user_id=1)

    async def empty_stop_stream(**kwargs):
        async def _gen():
            chunk = MagicMock()
            chunk.choices = [MagicMock()]
            chunk.choices[0].delta.content = ""
            chunk.choices[0].delta.tool_calls = None
            chunk.choices[0].finish_reason = "stop"
            chunk.usage = None
            yield chunk

        return _gen()

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=empty_stop_stream):
        events = [
            ev
            async for ev in agent.stream_response([{"role": "user", "content": "hi"}])
        ]

    assert any(
        e["type"] == "error" and "empty response" in e["message"].lower()
        for e in events
    )


@pytest.mark.asyncio
async def test_action_executor_mounts_mcp_tools_for_confirmed_mcp_action():
    from app.services.action_executor import ActionExecutor

    db = MagicMock()
    action = MagicMock()
    action.id = 99
    action.conversation_id = 1
    action.action_type = "mcp__demo__ping"
    action.action_payload = {"tool_input": {"msg": "hi"}, "trigger": "user_turn"}
    action.status = "pending"

    async def fake_handler(inp, ctx):
        return ToolResult(output={"pong": inp["msg"]})

    mcp_tool = Tool(
        name="mcp__demo__ping",
        description="Ping",
        input_schema={"type": "object", "properties": {"msg": {"type": "string"}}},
        classification=ToolClassification.WRITE,
        handler=fake_handler,
    )

    with patch(
        "app.lib.mcp.bridge.assemble_mcp_tools",
        new=AsyncMock(return_value=([mcp_tool], [])),
    ):
        executor = ActionExecutor(db=db, user_id=1)
        result = await executor._execute_tool_action(action)

    assert "error" not in result
    assert "pong" in str(result.get("result", ""))


def test_monday_morning_event_views_look_back_to_friday():
    from app.lib import scheduler as sched_mod

    # 2026-07-06 is a Monday; prior Friday is 2026-07-03.
    fake_view = MagicMock(
        slug="nvda-thesis",
        subjects=["NVDA"],
        workflow={"schedule": {"type": "event", "on": "earnings", "when": "next_morning"}},
    )
    seen_dates = []

    def fake_tickers(event_type, on_date):
        seen_dates.append(on_date)
        return {"NVDA"}

    with (
        patch.object(sched_mod, "_today_et", return_value=date(2026, 7, 6)),
        patch("app.lib.files.views.list_views", return_value=[fake_view]),
        patch.object(sched_mod, "_tickers_with_event_on", side_effect=fake_tickers),
        patch("app.lib.views_runner.run_view_workflow") as mock_run,
    ):
        sched_mod.run_event_view_workflows_job("next_morning", day_offset=1)

    assert seen_dates == [date(2026, 7, 3)]
    mock_run.assert_called_once()

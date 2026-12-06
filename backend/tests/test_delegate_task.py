"""Tests for delegate_task — isolated READ-only subagents, sync batch (issue #130).

Acceptance conditions written as RED tests first:
1. Child toolset is READ-only — WRITE/DESTRUCTIVE tools never reach the child.
2. Batch runs N children in parallel with a concurrency cap of 3.
3. Parent receives only the child summary — child intermediate tool calls
   never enter the parent's return payload.
4. Child runs are visible in the turn logs.

The child LLM is injected as a fake ``completion`` callable so no network or
real provider is touched.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.lib.agent.delegate_task import (
    build_delegate_task_tool,
    read_only_registry,
    run_child,
)
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.turn_logger import read_log


# ---------------------------------------------------------------------------
# Fake LiteLLM response builders (non-streaming shape)
# ---------------------------------------------------------------------------


def _msg(content=None, tool_calls=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls)
            )
        ],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )


def _tool_call(call_id, name, args):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )


def _fake_completion(responses):
    """Return an async completion callable that yields queued responses in order."""
    queue = list(responses)

    async def completion(**kwargs):
        return queue.pop(0)

    return completion


# ---------------------------------------------------------------------------
# 1. READ-only toolset
# ---------------------------------------------------------------------------


def test_read_only_registry_excludes_write_and_destructive():
    reg = read_only_registry()
    for name in reg.names:
        tool = reg.get(name)
        assert tool.classification == ToolClassification.READ, (
            f"child toolset leaked a non-READ tool: {name} ({tool.classification})"
        )


def test_read_only_registry_keeps_a_known_read_tool():
    # web_search is a standalone READ tool — the child must still research.
    reg = read_only_registry()
    assert "web_search" in reg.names


def test_read_only_registry_excludes_delegate_task_no_recursion():
    # A child must not be able to spawn grandchildren in v1.
    reg = read_only_registry()
    assert "delegate_task" not in reg.names


def test_delegate_task_registered_in_builtin_pool():
    from app.lib.agent.builtin_tools import build_builtin_registry

    assert "delegate_task" in build_builtin_registry().names


@pytest.mark.asyncio
async def test_child_never_executes_a_write_tool(tmp_path):
    """A child that asks for a WRITE tool gets a not-available error, never a mutation."""
    executed = []

    async def write_handler(inp, ctx):
        executed.append(inp)
        return ToolResult(output="mutated!")

    write_tool = Tool(
        name="delete_everything",
        description="destructive",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.DESTRUCTIVE,
        handler=write_handler,
    )

    completion = _fake_completion(
        [
            _msg(tool_calls=[_tool_call("c1", "delete_everything", {})]),
            _msg(content="done, could not delete"),
        ]
    )
    ctx = ToolContext(db=None, user_id=1)
    summary = await run_child(
        goal="try to delete",
        context="",
        registry=read_only_registry(),  # write_tool deliberately NOT in here
        ctx=ctx,
        model="anthropic/claude-sonnet-4-6",
        completion=completion,
        child_id=901,
        log_dir=tmp_path / "logs",
        scratchpad_dir=tmp_path / "scratch",
    )
    assert executed == [], "child executed a WRITE tool — isolation breach"
    assert "done" in summary


# ---------------------------------------------------------------------------
# 2 + 3. Batch, concurrency cap, parent sees only summaries
# ---------------------------------------------------------------------------


def _registry_with_probe():
    """A READ-only registry plus a deterministic fake READ tool named 'probe'."""
    calls = []

    async def probe_handler(inp, ctx):
        calls.append(inp)
        return ToolResult(output={"looked_at": inp.get("symbol")})

    reg = read_only_registry()
    reg._frozen = False  # test-only: add a fake tool then re-freeze
    reg.register(
        Tool(
            name="probe",
            description="fake read tool",
            input_schema={
                "type": "object",
                "properties": {"symbol": {"type": "string"}},
            },
            classification=ToolClassification.READ,
            handler=probe_handler,
        )
    )
    reg.freeze()
    return reg, calls


@pytest.mark.asyncio
async def test_batch_returns_only_summaries_not_tool_calls(tmp_path, monkeypatch):
    """Parent payload has one summary per task and no intermediate tool-call data."""
    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path / "logs"))
    reg, calls = _registry_with_probe()

    async def completion(**kwargs):
        # Once the scratchpad carries the probe result, summarize; else call probe.
        text = json.dumps(kwargs.get("messages", []))
        if "looked_at" in text:
            return _msg(content="summary DONE")
        return _msg(tool_calls=[_tool_call("c1", "probe", {"symbol": "AAPL"})])

    tool = build_delegate_task_tool(
        registry=reg,
        completion=completion,
        scratchpad_dir=tmp_path / "scratch",
    )
    ctx = ToolContext(db=None, user_id=1, conversation_id=5)
    result = await tool.handler(
        {
            "tasks": [
                {"goal": "analyze AAPL"},
                {"goal": "analyze MSFT"},
            ]
        },
        ctx,
    )
    assert result.error is None, result.error
    out = result.output
    assert isinstance(out["results"], list)
    assert len(out["results"]) == 2
    assert calls, "child never executed its READ tool"
    for r in out["results"]:
        assert set(r.keys()) <= {"goal", "summary"}
        assert "probe" not in json.dumps(r)  # no intermediate tool calls leaked
        assert r["summary"] == "summary DONE"


@pytest.mark.asyncio
async def test_batch_concurrency_capped_at_three(tmp_path):
    """With 6 tasks, no more than 3 children run at once."""
    live = 0
    peak = 0
    lock = asyncio.Lock()

    async def completion(**kwargs):
        nonlocal live, peak
        async with lock:
            live += 1
            peak = max(peak, live)
        await asyncio.sleep(0.02)
        async with lock:
            live -= 1
        return _msg(content="ok")

    tool = build_delegate_task_tool(
        registry=read_only_registry(),
        completion=completion,
        scratchpad_dir=tmp_path / "scratch",
    )
    ctx = ToolContext(db=None, user_id=1)
    await tool.handler(
        {"tasks": [{"goal": f"task {i}"} for i in range(6)]},
        ctx,
    )
    assert peak <= 3, f"concurrency cap breached: {peak} children ran at once"


# ---------------------------------------------------------------------------
# 4. Child visible in turn logs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_child_run_visible_in_turn_logs(tmp_path):
    log_dir = tmp_path / "logs"
    completion = _fake_completion([_msg(content="child summary")])
    ctx = ToolContext(db=None, user_id=1)
    await run_child(
        goal="research something",
        context="",
        registry=read_only_registry(),
        ctx=ctx,
        model="anthropic/claude-sonnet-4-6",
        completion=completion,
        child_id=777,
        log_dir=log_dir,
        scratchpad_dir=tmp_path / "scratch",
    )
    entries = read_log(777, log_dir=log_dir)
    events = {e["event"] for e in entries}
    assert "turn_start" in events, "child run left no turn_start in its log"
    assert "turn_end" in events, "child run left no turn_end in its log"


@pytest.mark.asyncio
async def test_child_scratchpad_is_isolated_per_child(tmp_path):
    """Each child writes its own conv_{child_id}.jsonl scratchpad."""
    scratch = tmp_path / "scratch"
    completion = _fake_completion([_msg(content="s")])
    ctx = ToolContext(db=None, user_id=1)
    await run_child(
        goal="g",
        context="",
        registry=read_only_registry(),
        ctx=ctx,
        model="anthropic/claude-sonnet-4-6",
        completion=completion,
        child_id=42,
        log_dir=tmp_path / "logs",
        scratchpad_dir=scratch,
    )
    assert (scratch / "conv_42.jsonl").exists()


# ---------------------------------------------------------------------------
# #320 — child parity: composite tools (gated per call), parent model, prompt
# ---------------------------------------------------------------------------


def test_read_only_registry_offers_composite_market_tools():
    """C188: children had no `stocks` at all — composite tools were dropped."""
    names = read_only_registry().names
    assert "stocks" in names
    assert "watchlist" in names  # its READ ops (list/items) are useful too


@pytest.mark.asyncio
async def test_composite_write_op_refused_in_child_without_running():
    reg = read_only_registry()
    res = await reg.get("watchlist").handler(
        {"operation": "add", "watchlist_id": 1, "symbol": "AAPL"},
        ToolContext(db=None, user_id=1),
    )
    assert res.is_error
    assert "not available to a subagent" in res.error


@pytest.mark.asyncio
async def test_composite_read_op_runs_in_child():
    from app.lib.agent.delegate_task import _gate_read_only

    seen = []

    async def handler(inp, ctx):
        seen.append(inp["operation"])
        return ToolResult(output="ok")

    tool = Tool(
        name="combo",
        description="",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.WRITE,
        handler=handler,
        dynamic_classification=lambda inp: (
            ToolClassification.READ
            if inp.get("operation") == "get"
            else ToolClassification.WRITE
        ),
    )
    gated = _gate_read_only(tool)
    ctx = ToolContext(db=None, user_id=1)
    assert gated.classification == ToolClassification.READ
    assert (await gated.handler({"operation": "get"}, ctx)).output == "ok"
    assert (await gated.handler({"operation": "put"}, ctx)).is_error
    assert seen == ["get"]


@pytest.mark.asyncio
async def test_children_use_the_parent_turn_model_and_full_rules(tmp_path):
    seen = []

    async def completion(**kwargs):
        seen.append(kwargs)
        return _msg(content="summary")

    tool = build_delegate_task_tool(
        registry=read_only_registry(),
        completion=completion,
        scratchpad_dir=tmp_path,
    )
    ctx = ToolContext(db=None, user_id=1, model="openrouter/z-ai/glm-5.3")
    res = await tool.handler({"goal": "g"}, ctx)
    assert not res.is_error
    assert seen[0]["model"] == "openrouter/z-ai/glm-5.3"
    system = seen[0]["messages"][0]["content"]
    assert "focused research subagent" in system
    assert "## Tool Usage Policy" in system  # shared stable system layer


def test_remember_fact_stays_out_of_the_child_pool():
    """remember_fact mutates; its dynamic READ only means 'auto-allow' (#128)."""
    assert "remember_fact" not in read_only_registry().names


# ---------------------------------------------------------------------------
# #321 — a stuck child can't hang the parent; every child logs turn_end
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hung_child_times_out_with_partial_findings(tmp_path):
    calls = 0

    async def completion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _msg(tool_calls=[_tool_call("c1", "probe", {"symbol": "LQD"})])
        await asyncio.sleep(3600)  # provider never answers

    reg, _ = _registry_with_probe()
    summary = await run_child(
        goal="g",
        context="",
        registry=reg,
        ctx=ToolContext(db=None, user_id=1),
        model="m",
        completion=completion,
        child_id=931,
        log_dir=tmp_path / "logs",
        scratchpad_dir=tmp_path / "scratch",
        budget_s=0.2,
    )
    assert summary.startswith("[child timed out after 0.2s")
    assert "LQD" in summary  # findings so far are handed back
    events = [e["event"] for e in read_log(931, log_dir=tmp_path / "logs")]
    assert events[-1] == "turn_end"


@pytest.mark.asyncio
async def test_parent_returns_when_one_child_hangs(tmp_path):
    async def completion(**kwargs):
        if "slow" in json.dumps(kwargs["messages"]):
            await asyncio.sleep(3600)
        return _msg(content="fast summary")

    tool = build_delegate_task_tool(
        registry=read_only_registry(),
        completion=completion,
        scratchpad_dir=tmp_path,
        child_budget_s=0.2,
    )
    res = await asyncio.wait_for(
        tool.handler(
            {"tasks": [{"goal": "fast"}, {"goal": "slow"}]},
            ToolContext(db=None, user_id=1),
        ),
        timeout=5,
    )
    summaries = [r["summary"] for r in res.output["results"]]
    assert summaries[0] == "fast summary"
    assert summaries[1].startswith("[child timed out")


@pytest.mark.asyncio
async def test_cancelled_child_still_logs_turn_end(tmp_path):
    started = asyncio.Event()

    async def completion(**kwargs):
        started.set()
        await asyncio.sleep(3600)

    task = asyncio.create_task(
        run_child(
            goal="g",
            context="",
            registry=read_only_registry(),
            ctx=ToolContext(db=None, user_id=1),
            model="m",
            completion=completion,
            child_id=932,
            log_dir=tmp_path / "logs",
            scratchpad_dir=tmp_path / "scratch",
        )
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    events = read_log(932, log_dir=tmp_path / "logs")
    assert [e["event"] for e in events][-1] == "turn_end"
    assert any(e.get("kind") == "cancelled" for e in events)


# ---------------------------------------------------------------------------
# #322 — children report live steps (UI only) and key failures as notices
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_child_emits_live_steps_and_missing_key_notice(tmp_path):
    emitted = []

    async def no_key(inp, ctx):
        return ToolResult(error="EXA_API_KEY not configured. Set it in config.")

    reg = ToolRegistry()
    reg.register(
        Tool(
            name="web_search",
            description="",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=no_key,
        )
    )
    reg.freeze()
    completion = _fake_completion(
        [
            _msg(tool_calls=[_tool_call("c1", "web_search", {"query": "q"})]),
            _msg(content="summary"),
        ]
    )
    tool = build_delegate_task_tool(
        registry=reg, completion=completion, scratchpad_dir=tmp_path
    )
    ctx = ToolContext(db=None, user_id=1, emit=emitted.append)
    res = await tool.handler({"goal": "find spreads"}, ctx)

    steps = [e for e in emitted if e["type"] == "subagent_step"]
    assert [s["status"] for s in steps] == [
        "started",
        "thinking",
        "tool",
        "thinking",
        "done",
    ]
    assert all(s["child"] == 0 and s["goal"] == "find spreads" for s in steps)
    tool_step = steps[2]
    assert tool_step["tool"] == "web_search" and tool_step["ok"] is False
    notices = [e for e in emitted if e["type"] == "notice"]
    assert notices and notices[0]["tool"] == "web_search"
    # isolation unchanged: the parent's payload is still summaries only
    assert res.output == {"results": [{"goal": "find spreads", "summary": "summary"}]}

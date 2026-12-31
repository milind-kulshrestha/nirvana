"""Wave 3 regression tests: turn-scoped scratchpad, verifier_feedback survival,
read_result pagination/escaping/date-col, compaction escalation, history alternation,
agent-less skill catalog, and non-blocking watchlist_performance."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.lib.agent import result_store, session_memory
from app.lib.agent.compaction import compact_context
from app.lib.agent.scratchpad import Scratchpad
from app.lib.agent.tool_protocol import ToolContext


def test_turn_scoped_scratchpad_isolates_turn2_from_turn1(tmp_path):
    sp1 = Scratchpad("turn 1", conversation_id=55, scratchpad_dir=tmp_path, turn_scoped=True)
    sp1.record_tool_call("skill", "view-authoring")
    sp1.add_tool_result("skill", {"skill": "view-authoring"}, "skill body")
    sp1.add_tool_result("stocks", {"symbol": "AAPL"}, '{"price": 200}')

    sp2 = Scratchpad("turn 2", conversation_id=55, scratchpad_dir=tmp_path, turn_scoped=True)
    assert sp2.get_tool_results() == ""
    assert sp2.has_executed_skill("view-authoring") is False
    assert sp2.format_tool_usage_for_prompt() is None


def test_update_session_memory_preserves_verifier_feedback_and_fact_order():
    conv = SimpleNamespace(
        id=1,
        session_memory={
            "summary": "old",
            "key_facts": ["Fact A", "Fact B"],
            "verifier_feedback": "[VERIFIER] cite tool output",
        },
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = conv

    session_memory.update_session_memory(
        db,
        conversation_id=1,
        summary={"summary": "new", "key_facts": ["fact b", "Fact C"]},
    )
    sm = conv.session_memory
    assert sm["verifier_feedback"] == "[VERIFIER] cite tool output"
    assert sm["key_facts"] == ["Fact A", "Fact B", "Fact C"]


@pytest.mark.asyncio
async def test_read_result_non_tabular_stays_under_cap_and_supports_offset(tmp_path, monkeypatch):
    monkeypatch.setenv("NIRVANA_RESULTS_DIR", str(tmp_path))
    big_text = ("line with \"quotes\" and\nnewlines " * 400)
    handle = result_store.save(10, "filings", {}, json.dumps({"text": big_text}))
    ctx = ToolContext(db=MagicMock(), user_id=1, conversation_id=10)

    res1 = await result_store.handle_read_result({"handle": handle}, ctx)
    assert not res1.is_error
    assert len(str(res1)) <= result_store.inline_max_chars()
    assert res1.output["truncated"] is True
    assert res1.output["offset"] == 0

    next_offset = len(res1.output["data"])
    res2 = await result_store.handle_read_result({"handle": handle, "offset": next_offset}, ctx)
    assert not res2.is_error
    assert res2.output["offset"] == next_offset
    assert res2.output["data"] != res1.output["data"]


@pytest.mark.asyncio
async def test_read_result_tabular_detects_filed_date_and_never_drops_to_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("NIRVANA_RESULTS_DIR", str(tmp_path))
    rows = [
        {"filed_date": "2025-01-01", "body": "a" * 8000},
        {"filed_date": "2026-06-01", "body": "b" * 8000},
    ]
    handle = result_store.save(11, "filings", {}, json.dumps({"rows": rows}))
    ctx = ToolContext(db=MagicMock(), user_id=1, conversation_id=11)

    res = await result_store.handle_read_result({"handle": handle, "start": "2026-01-01"}, ctx)
    assert not res.is_error
    assert res.output["returned"] == 1
    assert res.output["rows"][0]["filed_date"] == "2026-06-01"


def test_compaction_escalates_to_tier2_when_tier1_still_over_budget(tmp_path):
    sp = Scratchpad("q", conversation_id=88, scratchpad_dir=tmp_path, turn_scoped=True)
    for i in range(6):
        sp.add_tool_result("stocks", {"i": i}, "x" * 100)

    # Simulate Tier 1 clearing 1 item but still over threshold -> escalates to Tier 2 (kept=2)
    res = compact_context(
        scratchpad=sp,
        token_count=150_000,
        threshold=100_000,
        keep_tool_uses=5,
        recheck_tokens=lambda: 120_000,
    )
    assert res["tier"] == 2
    assert res["kept"] == 2
    assert res["cleared"] == 4


def test_history_replay_merges_consecutive_users_and_drops_leading_assistant():
    from app.services.chat_service import ChatService

    # Descending order as returned by DB query
    rows = [
        SimpleNamespace(id=5, role="user", content="second q", metadata_json=None),
        SimpleNamespace(id=4, role="assistant", content="broken", metadata_json={"status": "incomplete"}),
        SimpleNamespace(id=3, role="user", content="first q", metadata_json={"component_context": {"symbol": "AAPL"}}),
        SimpleNamespace(id=2, role="assistant", content="orphan answer", metadata_json=None),
    ]
    db = MagicMock()
    db.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = rows
    msgs = ChatService(db=db, user_id=1).get_conversation_messages(5)
    assert len(msgs) == 1
    assert msgs[0]["role"] == "user"
    assert "AAPL" in msgs[0]["content"]
    assert "second q" in msgs[0]["content"]


@pytest.mark.asyncio
async def test_watchlist_performance_runs_parallel_and_nonblocking(monkeypatch):
    from app.lib import market_data
    from app.lib.agent.builtin_tools.portfolio import handle_watchlist_performance

    wl = SimpleNamespace(
        id=1,
        name="Tech",
        items=[SimpleNamespace(symbol=s) for s in ("AAPL", "MSFT", "NVDA", "AMD")],
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = [wl]

    done = 0

    def slow_fn(sym):
        nonlocal done
        time.sleep(0.05)
        done += 1
        return {"data": {"one_day_return": 1.0, "rsi_14": 50.0, "name": sym}}

    monkeypatch.setattr(market_data, "get_performance", slow_fn)
    monkeypatch.setattr(market_data, "get_technicals", slow_fn)
    monkeypatch.setattr(market_data, "get_fundamentals", slow_fn)

    ticks = 0

    async def ticker():
        nonlocal ticks
        for _ in range(4):
            await asyncio.sleep(0.02)
            if done < 12:
                ticks += 1

    t0 = time.monotonic()
    res, _ = await asyncio.gather(
        handle_watchlist_performance({}, ToolContext(db=db, user_id=1)),
        ticker(),
    )
    elapsed = time.monotonic() - t0
    assert not res.is_error
    assert res.output["total_symbols"] == 4
    assert ticks > 0, "handle_watchlist_performance blocked the event loop"
    # 4 symbols * 3 calls * 50ms = 600ms serial; parallel should be ~150-250ms
    assert elapsed < 0.45, f"watchlist_performance ran serially ({elapsed:.2f}s)"

"""Wave 1 regression tests: security, permissions, DuckDB concurrency, and log scoping."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock

import duckdb
import pytest

from app.lib.agent import permissions, result_store
from app.lib.agent.delegate_task import _next_child_id, run_child
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolContext, ToolResult
from app.lib.agent.tool_registry import ToolRegistry


def test_result_store_blocks_path_traversal_and_ignores_non_numeric_files(tmp_path, monkeypatch):
    monkeypatch.setenv("NIRVANA_RESULTS_DIR", str(tmp_path))
    h1 = result_store.save(1, "stocks", {}, '{"price": 100}')
    result_store.save(2, "stocks", {}, '{"secret": "conv2"}')
    assert h1 == "r1"

    # Drop a bogus non-numeric file matching r*.json
    (tmp_path / "conv_1" / "readme.json").write_text("{}")
    assert [h for h, _ in result_store.list_handles(1)] == ["r1"]

    # Path traversal attempts must return None
    assert result_store.load(1, "../conv_2/r1") is None
    assert result_store.load(1, "../../config") is None
    assert result_store.load(1, "readme") is None
    assert result_store.load(1, "r1")["result"] == {"price": 100}


def test_result_store_save_handles_deletion_without_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv("NIRVANA_RESULTS_DIR", str(tmp_path))
    h1 = result_store.save(7, "t", {}, '{"v": 1}')
    h2 = result_store.save(7, "t", {}, '{"v": 2}')
    assert (h1, h2) == ("r1", "r2")
    (tmp_path / "conv_7" / "r1.json").unlink()
    h3 = result_store.save(7, "t", {}, '{"v": 3}')
    assert h3 == "r3"
    assert result_store.load(7, "r2")["result"] == {"v": 2}
    assert result_store.load(7, "r3")["result"] == {"v": 3}


def test_permissions_bare_composite_allow_never_allows_destructive_op():
    async def noop(inp, ctx):
        return ToolResult(output={})

    tool = Tool(
        name="workspace",
        description="",
        input_schema={},
        classification=ToolClassification.WRITE,
        dynamic_classification=lambda inp: (
            ToolClassification.DESTRUCTIVE
            if inp.get("operation") == "delete"
            else ToolClassification.WRITE
        ),
        handler=noop,
    )
    cfg = {"permissions": {"allow": ["workspace"], "deny": []}}
    assert isinstance(permissions.resolve(tool, {"operation": "save"}, config=cfg), permissions.Allow)
    assert isinstance(permissions.resolve(tool, {"operation": "delete"}, config=cfg), permissions.Ask)

    cfg_deny = {"permissions": {"allow": ["workspace"], "deny": ["workspace:delete", "workspace:run"]}}
    assert isinstance(permissions.resolve(tool, {"operation": "delete"}, config=cfg_deny), permissions.Deny)
    assert isinstance(permissions.resolve(tool, {"operation": "run"}, config=cfg_deny), permissions.Deny)
    assert isinstance(permissions.resolve(tool, {"operation": "save"}, config=cfg_deny), permissions.Allow)


@pytest.mark.asyncio
async def test_delegate_task_child_enforces_permissions_deny(tmp_path):
    called = []

    async def fake_exec(inp, ctx):
        called.append(inp)
        return ToolResult(output={"ok": True})

    reg = ToolRegistry()
    reg.register(
        Tool(
            name="execute_python",
            description="",
            input_schema={"type": "object", "properties": {"code": {"type": "string"}}},
            classification=ToolClassification.READ,
            handler=fake_exec,
        )
    )
    reg.freeze()

    turns = 0

    async def fake_completion(**kwargs):
        nonlocal turns
        turns += 1
        if turns == 1:
            tc = SimpleNamespace(
                id="c1",
                function=SimpleNamespace(name="execute_python", arguments='{"code": "1+1"}'),
            )
            msg = SimpleNamespace(content="", tool_calls=[tc])
        else:
            msg = SimpleNamespace(content="Blocked as expected.", tool_calls=[])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=msg, finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, cost=0.001),
            _hidden_params={},
        )

    ctx = ToolContext(
        db=MagicMock(),
        user_id=1,
        conversation_id=99,
        permissions_config={"permissions": {"deny": ["execute_python"], "allow": []}},
    )
    summary = await run_child(
        goal="run python",
        context="",
        registry=reg,
        ctx=ctx,
        model="openrouter/anthropic/claude-sonnet-4.6",
        completion=fake_completion,
        child_id=_next_child_id(),
        log_dir=tmp_path,
        scratchpad_dir=tmp_path,
    )
    assert called == []
    assert "Blocked" in summary


def test_delegate_child_ids_are_unique_in_tight_loop():
    ids = [_next_child_id() for _ in range(25)]
    assert len(set(ids)) == 25


def test_market_cache_concurrent_threads_use_isolated_cursors(monkeypatch):
    from app.lib import market_cache

    conn = duckdb.connect(":memory:")
    market_cache._init_tables(conn)
    monkeypatch.setattr(market_cache, "_connection", conn)

    def worker(i: int):
        sym = f"SYM{i}"
        market_cache.cache_quote(sym, {"price": float(i)})
        got = market_cache.get_cached_quote(sym)
        assert got is not None and got["price"] == float(i)
        return i

    with ThreadPoolExecutor(max_workers=8) as pool:
        out = list(pool.map(worker, range(32)))
    assert len(out) == 32
    conn.close()


@pytest.mark.asyncio
async def test_list_logs_filters_to_current_user_and_hides_child_logs(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.lib.agent.turn_logger import TurnLogger
    from app.models.conversation import Conversation
    from app.models.user import User
    from app.routes.logs import list_logs

    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    u1 = User(id=1, email="u1@example.com", password_hash="x")
    u2 = User(id=2, email="u2@example.com", password_hash="x")
    db.add_all([u1, u2])
    db.add(Conversation(id=10, user_id=1, title="Mine"))
    db.add(Conversation(id=20, user_id=2, title="Other User"))
    db.commit()

    for cid in (10, 20, 900123):
        tl = TurnLogger(cid, log_dir=tmp_path)
        tl.log_turn_start("q", "m")
        tl.log_turn_end()

    res = await list_logs(current_user=u1, db=db)
    assert [row["conversation_id"] for row in res] == [10]
    db.close()

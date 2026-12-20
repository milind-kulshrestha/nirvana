"""Tests for Slice 1: scratchpad composite keying, short-ticker similarity,
and research-standard prompt prose."""

from pathlib import Path

from app.lib.agent.prompts import TOOL_PROSE, system_layer
from app.lib.agent.scratchpad import Scratchpad, extract_query_arg


class TestScratchpadCompositeKeying:
    def test_different_operations_on_same_symbol_do_not_warn_similar(self, tmp_path: Path):
        sp = Scratchpad("analyze AAPL", conversation_id=101, scratchpad_dir=tmp_path)
        k_quote = Scratchpad.tool_call_key("stocks", {"operation": "quote", "symbol": "AAPL"})
        k_fund = Scratchpad.tool_call_key(
            "stocks", {"operation": "fundamentals", "symbol": "AAPL"}
        )
        k_hist = Scratchpad.tool_call_key("stocks", {"operation": "history", "symbol": "AAPL"})

        sp.record_tool_call(k_quote, extract_query_arg({"operation": "quote", "symbol": "AAPL"}))
        check_fund = sp.can_call_tool(
            k_fund, extract_query_arg({"operation": "fundamentals", "symbol": "AAPL"})
        )
        assert check_fund["warning"] is None

        sp.record_tool_call(
            k_fund, extract_query_arg({"operation": "fundamentals", "symbol": "AAPL"})
        )
        check_hist = sp.can_call_tool(
            k_hist, extract_query_arg({"operation": "history", "symbol": "AAPL"})
        )
        assert check_hist["warning"] is None

    def test_multi_symbol_fanout_does_not_trip_3_call_limit(self, tmp_path: Path):
        sp = Scratchpad("compare 6 ETFs", conversation_id=102, scratchpad_dir=tmp_path)
        for sym in ("SPY", "IWM", "QQQ", "LQD", "TLT", "HYG"):
            key = Scratchpad.tool_call_key("stocks", {"operation": "history", "symbol": sym})
            q = extract_query_arg({"operation": "history", "symbol": sym})
            assert sp.can_call_tool(key, q)["warning"] is None
            sp.record_tool_call(key, q)

    def test_short_two_letter_tickers_are_not_flagged_as_similar(self, tmp_path: Path):
        """GE and MS must not both tokenize to empty set and score Jaccard 1.0."""
        sp = Scratchpad("compare GE and MS", conversation_id=103, scratchpad_dir=tmp_path)
        key = Scratchpad.tool_call_key("stocks", {"operation": "quote", "symbol": "GE"})
        sp.record_tool_call(key, "GE")
        check = sp.can_call_tool(key, "MS")
        assert check["warning"] is None

    def test_exact_duplicate_symbol_still_warns(self, tmp_path: Path):
        sp = Scratchpad("quote AAPL twice", conversation_id=104, scratchpad_dir=tmp_path)
        key = Scratchpad.tool_call_key("stocks", {"operation": "quote", "symbol": "AAPL"})
        sp.record_tool_call(key, "AAPL")
        check = sp.can_call_tool(key, "AAPL")
        assert check["warning"] is not None
        assert "AAPL" in check["warning"]

    def test_macro_series_id_tracked_per_series(self, tmp_path: Path):
        sp = Scratchpad("credit spread", conversation_id=105, scratchpad_dir=tmp_path)
        key = Scratchpad.tool_call_key("macro", {"operation": "series", "series_id": "BAA"})
        q_baa = extract_query_arg({"operation": "series", "series_id": "BAA"})
        q_aaa = extract_query_arg({"operation": "series", "series_id": "AAA"})
        assert q_baa == "BAA"
        sp.record_tool_call(key, q_baa)
        assert sp.can_call_tool(key, q_aaa)["warning"] is None
        assert sp.can_call_tool(key, q_baa)["warning"] is not None

    def test_replay_log_restores_composite_keys(self, tmp_path: Path):
        sp1 = Scratchpad("replay test", conversation_id=106, scratchpad_dir=tmp_path)
        sp1.add_tool_result("stocks", {"operation": "quote", "symbol": "AAPL"}, '{"ok": true}')
        sp2 = Scratchpad("replay test", conversation_id=106, scratchpad_dir=tmp_path)
        k_quote = Scratchpad.tool_call_key("stocks", {"operation": "quote", "symbol": "AAPL"})
        k_fund = Scratchpad.tool_call_key(
            "stocks", {"operation": "fundamentals", "symbol": "AAPL"}
        )
        assert sp2.can_call_tool(k_quote, "AAPL")["warning"] is not None
        assert sp2.can_call_tool(k_fund, "AAPL")["warning"] is None


class TestSystemPromptResearchStandard:
    def test_tool_prose_covers_core_research_tools(self):
        required = {
            "stocks",
            "macro",
            "execute_python",
            "read_result",
            "delegate_task",
            "workspace",
            "get_portfolio",
            "get_market_internals",
            "web_search",
        }
        missing = required - set(TOOL_PROSE.keys())
        assert not missing, f"Missing TOOL_PROSE entries: {missing}"

    def test_system_layer_includes_research_standard(self):
        prompt = system_layer()
        assert "## Research Standard" in prompt
        assert "execute_python" in prompt
        assert "nirvana_data" in prompt


class TestHandleVisibilityAndSubagentHandoff:
    def test_scratchpad_exposes_handle_on_inline_results(self, tmp_path: Path):
        sp = Scratchpad("check AAPL", conversation_id=201, scratchpad_dir=tmp_path)
        sp.add_tool_result(
            "stocks",
            {"operation": "quote", "symbol": "AAPL"},
            '{"data": {"price": 210.5}}',
            tool_use_id="t1",
            handle="r1",
        )
        rendered = sp.get_tool_results()
        assert "[r1]" in rendered
        assert "210.5" in rendered

    def test_nirvana_data_bridge_lists_stored_results(self, tmp_path: Path):
        from app.lib.agent import result_store
        from app.lib.agent.code_execution import inject_data_bridge, run_python

        result_store.save(
            202,
            "macro",
            {"operation": "series", "series_id": "BAA"},
            '{"data": {"observations": [{"date": "2020-01-01", "value": 3.5}]}}',
        )
        ws = tmp_path / "exec_ws"
        ws.mkdir()
        inject_data_bridge(ws, db_path=tmp_path / "empty.duckdb", conversation_id=202)
        res = run_python(
            "import json, nirvana_data\n"
            "print(json.dumps(nirvana_data.list_results()))\n",
            workspace=ws,
        )
        assert res.exit_code == 0, res.stderr
        items = __import__("json").loads(res.stdout)
        assert len(items) == 1
        assert items[0]["handle"] == "r1"
        assert items[0]["tool"] == "macro"
        assert items[0]["args"]["series_id"] == "BAA"

    def test_delegate_child_prompt_requests_handles_and_gaps(self, tmp_path: Path):
        import asyncio
        from types import SimpleNamespace
        from app.lib.agent.delegate_task import read_only_registry, run_child
        from app.lib.agent.tool_protocol import ToolContext

        captured_system = []

        async def fake_completion(**kwargs):
            captured_system.append(kwargs["messages"][0]["content"])
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="summary", tool_calls=None),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
            )

        asyncio.run(
            run_child(
                goal="pull BAA",
                context="",
                registry=read_only_registry(),
                ctx=ToolContext(db=None, user_id=1, conversation_id=203),
                model="anthropic/claude-sonnet-4-6",
                completion=fake_completion,
                child_id=900203,
                log_dir=tmp_path / "logs",
                scratchpad_dir=tmp_path / "scratch",
            )
        )
        assert captured_system
        assert "handle" in captured_system[0].lower()
        assert "gap" in captured_system[0].lower()


class TestVerifierProvenanceAndInTurnRepair:
    def test_execute_python_stdout_and_artifacts_count_as_provenance(self):
        from app.lib.agent.claims_verifier import verify_analysis
        from app.lib.agent.numeric_claims import _extract_numeric_artifact

        session_calls = {
            "py_1": {
                "stdout": "Annualized return: 12.4%\nSharpe: 1.35x\nEnding value: $15,240.50\n",
                "stderr": "",
                "exit_code": 0,
                "timed_out": False,
                "artifacts": [
                    {
                        "name": "summary.csv",
                        "render_hint": "table",
                        "content": "metric,value\nmax_drawdown,-18.2\n",
                    }
                ],
            }
        }
        prose = (
            "The strategy returned 12.4% annualized (1.35x Sharpe), reaching $15,240.50 "
            "with a 18.2% max drawdown."
        )
        artifact = _extract_numeric_artifact(prose, session_tool_calls=session_calls)
        assert len(artifact.claims) == 4
        vr = verify_analysis(artifact, session_tool_calls=session_calls)
        assert vr.passed, vr.disclosure

    def test_failed_execute_python_does_not_launder_provenance(self):
        from app.lib.agent.claims_verifier import verify_analysis
        from app.lib.agent.numeric_claims import _extract_numeric_artifact

        session_calls = {
            "py_err": {
                "stdout": "Guess: $999.00",
                "stderr": "ZeroDivisionError",
                "exit_code": 1,
                "timed_out": False,
                "artifacts": [],
            }
        }
        artifact = _extract_numeric_artifact(
            "The value is $999.00.", session_tool_calls=session_calls
        )
        vr = verify_analysis(artifact, session_tool_calls=session_calls)
        assert not vr.passed

    def test_in_turn_verifier_repair_fixes_unprovenanced_draft_before_done(self):
        import asyncio
        from unittest.mock import MagicMock, patch
        from app.lib.agent.config import HarnessConfig
        from app.lib.agent.harness import InvestmentAgent
        from app.lib.agent.tool_protocol import (
            Tool,
            ToolClassification,
            ToolContext,
            ToolResult,
        )
        from app.lib.agent.tool_registry import ToolRegistry

        def _chunk(content=None, tool_calls=None, finish_reason=None):
            c = MagicMock()
            c.choices = [MagicMock()]
            c.choices[0].delta.content = content
            c.choices[0].delta.reasoning_content = None
            c.choices[0].delta.tool_calls = tool_calls
            c.choices[0].finish_reason = finish_reason
            c.usage = (
                MagicMock(prompt_tokens=10, completion_tokens=5)
                if finish_reason
                else None
            )
            c._hidden_params = None
            return c

        async def fake_quote(inp, ctx):
            return ToolResult(output={"data": {"price": 187.25}, "meta": {"symbol": "AAPL"}})

        reg = ToolRegistry()
        reg.register(
            Tool(
                name="quote_mock",
                description="mock quote",
                input_schema={"type": "object", "properties": {}},
                classification=ToolClassification.READ,
                handler=fake_quote,
            )
        )
        reg.freeze()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        agent = InvestmentAgent.__new__(InvestmentAgent)
        agent.user_id = 1
        agent.db = db
        agent.conversation_id = 301
        agent.model = "anthropic/claude-sonnet-4-6"
        agent.system_prompt = "Test"
        agent.skill_manager = MagicMock()
        agent.config = HarnessConfig(max_verifier_repairs=1)
        agent.registry = reg
        agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=301)

        step = 0

        async def fake_acompletion(**kwargs):
            nonlocal step
            step += 1
            if step == 1:
                # Ungrounded draft -> verifier triggers 1 in-turn retry
                chunks = [
                    _chunk(content="AAPL is around $200.00."),
                    _chunk(finish_reason="stop"),
                ]
            elif step == 2:
                # Model repairs by calling the quote tool
                tc = MagicMock()
                tc.index = 0
                tc.id = "q1"
                tc.function = MagicMock()
                tc.function.name = "quote_mock"
                tc.function.arguments = "{}"
                chunks = [_chunk(tool_calls=[tc]), _chunk(finish_reason="tool_calls")]
            else:
                chunks = [
                    _chunk(content="AAPL trades at $187.25."),
                    _chunk(finish_reason="stop"),
                ]

            async def _gen():
                for ch in chunks:
                    yield ch

            return _gen()

        async def _run():
            with patch(
                "app.lib.agent.harness.litellm.acompletion",
                side_effect=fake_acompletion,
            ):
                return [
                    e
                    async for e in agent.stream_response(
                        [{"role": "user", "content": "AAPL price?"}]
                    )
                ]

        events = asyncio.run(_run())
        types = [e["type"] for e in events]
        assert "verifier_retry" in types
        assert "verifier_disclosure" not in types
        done = next(e for e in events if e["type"] == "done")
        assert "$187.25" in done["content"]

    def test_subagent_stored_result_counts_as_parent_provenance(self):
        import asyncio
        from unittest.mock import MagicMock, patch
        from app.lib.agent import result_store
        from app.lib.agent.config import HarnessConfig
        from app.lib.agent.harness import InvestmentAgent
        from app.lib.agent.tool_protocol import ToolContext
        from app.lib.agent.tool_registry import ToolRegistry

        # Simulate a delegated child having stored a result under parent conv 302
        result_store.save(
            302,
            "stocks",
            {"operation": "quote", "symbol": "MSFT"},
            '{"data": {"price": 415.60}, "meta": {"symbol": "MSFT"}}',
        )

        def _chunk(content=None, finish_reason=None):
            c = MagicMock()
            c.choices = [MagicMock()]
            c.choices[0].delta.content = content
            c.choices[0].delta.reasoning_content = None
            c.choices[0].delta.tool_calls = None
            c.choices[0].finish_reason = finish_reason
            c.usage = (
                MagicMock(prompt_tokens=10, completion_tokens=5)
                if finish_reason
                else None
            )
            c._hidden_params = None
            return c

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        agent = InvestmentAgent.__new__(InvestmentAgent)
        agent.user_id = 1
        agent.db = db
        agent.conversation_id = 302
        agent.model = "anthropic/claude-sonnet-4-6"
        agent.system_prompt = "Test"
        agent.skill_manager = MagicMock()
        agent.config = HarnessConfig()
        agent.registry = ToolRegistry()
        agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=302)

        async def fake_acompletion(**kwargs):
            async def _gen():
                yield _chunk(content="MSFT trades at $415.60.")
                yield _chunk(finish_reason="stop")

            return _gen()

        async def _run():
            with patch(
                "app.lib.agent.harness.litellm.acompletion",
                side_effect=fake_acompletion,
            ):
                return [
                    e
                    async for e in agent.stream_response(
                        [{"role": "user", "content": "MSFT?"}]
                    )
                ]

        events = asyncio.run(_run())
        assert not any(e["type"] == "verifier_disclosure" for e in events)
        assert not any(e["type"] == "verifier_retry" for e in events)



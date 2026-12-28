"""Regression tests enforcing prompt, skill, agent, and runner consistency."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.lib.agent.models import LEGACY_BUILTINS
from app.lib.agent.prompts import TOOL_PROSE, session_layer, system_layer
from app.lib.alerts.dispatch import _build_investigation_prompt
from app.lib.files import agents as agents_files
from app.lib.views_runner import _earnings_summary_workflow

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class TestStarterContentContracts:
    def test_starter_agents_use_current_registry_models(self):
        for path in sorted((DATA_DIR / "starter_agents").glob("*.md")):
            agent = agents_files._build_agent(path.stem, path, path.read_text())
            if agent.model:
                assert agent.model not in LEGACY_BUILTINS, (
                    f"{path.name} still pins legacy model id {agent.model!r}"
                )

    def test_alert_setup_uses_alerts_tool_and_honest_delivery(self):
        text = (DATA_DIR / "starter_skills/alert-setup/SKILL.md").read_text()
        assert 'alerts(operation="create"' in text
        assert "create_monitor(symbol, direction" not in text
        assert "Companion Inbox" in text
        assert "desktop notification" in text

    def test_daily_briefing_calls_watchlist_list_or_performance_before_items(self):
        text = (DATA_DIR / "starter_agents/daily-briefing.md").read_text()
        assert 'watchlist(operation="list")' in text or 'watchlist(operation="performance")' in text
        assert 'watchlist(operation="items")' not in text

    def test_quick_quote_matches_quote_payload_fields(self):
        text = (DATA_DIR / "starter_skills/quick-quote/SKILL.md").read_text()
        assert "market cap ${cap}" not in text
        assert "{minutes-old}" not in text
        assert "meta.as_of" in text

    def test_sec_citation_instructions_never_suggest_page_numbers(self):
        cite_sec = (DATA_DIR / "starter_custom-instructions/cite-sec.md").read_text()
        recap = (DATA_DIR / "starter_skills/earnings-recap/SKILL.md").read_text()
        assert "p. 18" not in cite_sec
        assert "p. 12" not in recap
        assert "&lt;" not in recap and "&gt;" not in recap

    def test_portfolio_risk_uses_python_and_alerts_tool(self):
        text = (DATA_DIR / "starter_skills/portfolio-risk/SKILL.md").read_text()
        assert "no Python needed" not in text
        assert "create_monitor" not in text
        assert 'alerts(operation="create")' in text

    def test_view_authoring_and_artifact_builder_document_live_compute_blocks(self):
        va = (DATA_DIR / "starter_skills/view-authoring/SKILL.md").read_text()
        ab = (DATA_DIR / "starter_agents/artifact-builder.md").read_text()
        assert '"script"' in va
        assert '"script"' in ab

    def test_starter_view_workflows_include_block_kind_contract(self):
        for name in ("daily-market-summary.json", "weekly-market-summary.json"):
            data = json.loads((DATA_DIR / "starter_views" / name).read_text())
            prompt = data["workflow"]["prompt"]
            assert "schema_version" in prompt
            assert "kind" in prompt
            assert "markdown" in prompt


class TestSystemAndSubagentPromptConsistency:
    def test_tool_prose_covers_all_active_tools_and_omits_legacy(self):
        expected = {
            "stocks",
            "filings",
            "macro",
            "execute_python",
            "read_result",
            "delegate_task",
            "get_portfolio",
            "watchlist",
            "alerts",
            "calendar",
            "workspace",
            "get_market_internals",
            "get_news_items",
            "get_signal_history",
            "get_signal_convergence",
            "record_signals",
            "web_search",
            "web_fetch",
            "save_script",
            "run_script",
            "list_scripts",
            "delete_script",
            "list_scheduled_jobs",
            "get_user_memory",
            "remember_fact",
            "forget_fact",
            "search_conversations",
            "skill",
            "skill_manage",
            "export_report",
            "undo_last_action",
            "add_model",
        }
        assert expected <= set(TOOL_PROSE.keys())
        for legacy in ("propose_action", "create_monitor", "heartbeat"):
            assert legacy not in TOOL_PROSE

    def test_system_layer_read_only_excludes_write_tools_and_write_section(self):
        ro = system_layer(read_only=True)
        assert "## Write Tools & Confirmation" not in ro
        assert "- **alerts**:" not in ro
        assert "- **export_report**:" not in ro
        assert "- **stocks**:" in ro

    def test_system_layer_respects_denied_tools(self):
        prompt = system_layer(denied_tools={"execute_python"})
        assert "- **execute_python**:" not in prompt
        assert "`execute_python` is disabled in this run" in prompt

    def test_delegate_child_prompt_includes_current_date_and_no_write_section(
        self, tmp_path: Path
    ):
        from app.lib.agent.delegate_task import read_only_registry, run_child
        from app.lib.agent.tool_protocol import ToolContext

        captured = []

        async def fake_completion(**kwargs):
            captured.append(kwargs["messages"][0]["content"])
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
                goal="pull AAPL",
                context="",
                registry=read_only_registry(),
                ctx=ToolContext(db=None, user_id=1, conversation_id=501),
                model="openrouter/anthropic/claude-sonnet-4.6",
                completion=fake_completion,
                child_id=900501,
                log_dir=tmp_path / "logs",
                scratchpad_dir=tmp_path / "scratch",
            )
        )
        assert captured
        assert "Current date:" in captured[0]
        assert "## Write Tools & Confirmation" not in captured[0]


class TestRunnerAndMemoryPromptFixes:
    def test_alert_investigation_prompt_reads_breaking_headline_key(self):
        prompt = _build_investigation_prompt(
            {
                "symbol": "NVDA",
                "condition_type": "news_breaking",
                "breaking": {
                    "headline": "NVDA announces next-gen Blackwell Ultra",
                    "importance": 88,
                },
            }
        )
        assert "NVDA announces next-gen Blackwell Ultra" in prompt

    def test_earnings_summary_workflow_uses_valid_view_block_schema(self):
        wf = _earnings_summary_workflow("AAPL", "2026-08-11", "earnings-aapl-2026-08-11")
        prompt = wf["prompt"]
        assert "prose blocks" not in prompt
        assert "schema_version: 1" in prompt
        assert "markdown" in prompt

    def test_session_layer_renders_key_facts(self):
        rendered = session_layer(
            session_summary="Compared AAPL and MSFT.",
            session_key_facts=["AAPL P/E 28.4x", "User prefers 5-year horizon"],
        )
        assert "Compared AAPL and MSFT." in rendered
        assert "AAPL P/E 28.4x" in rendered
        assert "User prefers 5-year horizon" in rendered

    @pytest.mark.asyncio
    async def test_session_memory_extractor_includes_assistant_response_and_prior(self):
        from app.lib.agent.session_memory import extract_session_summary

        mock_resp = MagicMock()
        mock_resp.choices = [MagicMock()]
        mock_resp.choices[0].message.content = json.dumps(
            {"summary": "Updated rolling summary", "key_facts": ["Fact A"]}
        )
        mock_resp.choices[0].finish_reason = "stop"
        mock_resp.usage = MagicMock(prompt_tokens=10, completion_tokens=5)
        mock_resp._hidden_params = {"response_cost": 0.0001}

        captured = {}

        async def fake_acompletion(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            side_effect=fake_acompletion,
        ):
            res = await extract_session_summary(
                tool_results="quote(AAPL) -> 187.32",
                query="Check AAPL",
                assistant_response="AAPL trades at $187.32 with steady margins.",
                prior_summary="Earlier compared MSFT valuation.",
                api_key="k",
            )
        assert res.is_success
        user_msg = captured["messages"][1]["content"]
        assert "Earlier compared MSFT valuation." in user_msg
        assert "AAPL trades at $187.32 with steady margins." in user_msg

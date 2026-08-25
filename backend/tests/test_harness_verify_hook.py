"""End-of-turn verification hook wired into stream_response (#277).

A turn that surfaces a numeric figure with no tool-call provenance must get the
verifier disclosure appended to its answer; a turn with no figures passes
through unmodified.
"""

import pytest
from unittest.mock import MagicMock, patch


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    )
    return chunk


def _build_agent(db):
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.tool_registry import ToolRegistry
    from app.lib.agent.tool_protocol import ToolContext

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = None
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "You are helpful."
    agent.skill_manager = MagicMock()
    agent.skill_manager.get_skills_for_prompt.return_value = ""
    agent.config = DEFAULT_HARNESS_CONFIG
    agent.registry = ToolRegistry()
    agent.tool_context = ToolContext(db=db, user_id=1)
    return agent


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    return db


async def _run(text):
    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content=text)
            yield _make_chunk(finish_reason="stop")

        return _gen()

    db = _mock_db()
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)
    return events


@pytest.mark.asyncio
async def test_unprovenanced_figure_appends_disclosure():
    events = await _run("The stock trades at $42.00 today.")
    done = next(e for e in events if e["type"] == "done")
    assert "Incomplete" in done["content"]
    assert "provenance" in done["content"]
    assert "$42.00 today" in done["content"]  # original prose preserved


@pytest.mark.asyncio
async def test_no_figures_passes_unmodified():
    events = await _run("A purely qualitative take, no numbers here.")
    done = next(e for e in events if e["type"] == "done")
    assert done["content"] == "A purely qualitative take, no numbers here."

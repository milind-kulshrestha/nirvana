"""End-of-turn verification hook wired into stream_response (#277, #279).

#277: verifier runs after every numeric turn.
#279: failed verification yields a discrete verifier_disclosure event (not
      prose decoration), and stores feedback in session_memory for injection
      into the next turn's context.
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


def _build_agent(db, conversation_id=None):
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.tool_registry import ToolRegistry
    from app.lib.agent.tool_protocol import ToolContext

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = conversation_id
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "You are helpful."
    agent.skill_manager = MagicMock()
    agent.skill_manager.get_skills_for_prompt.return_value = ""
    agent.config = DEFAULT_HARNESS_CONFIG
    agent.registry = ToolRegistry()
    agent.tool_context = ToolContext(db=db, user_id=1)
    return agent


def _mock_db(conversation=None):
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = conversation
    return db


async def _run(text, db=None, conversation_id=None):
    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content=text)
            yield _make_chunk(finish_reason="stop")

        return _gen()

    if db is None:
        db = _mock_db()
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db, conversation_id=conversation_id)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)
    return events


@pytest.mark.asyncio
async def test_unprovenanced_figure_yields_disclosure_event():
    """Failed verification → discrete verifier_disclosure event (not inline prose)."""
    events = await _run("The stock trades at $42.00 today.")
    done = next(e for e in events if e["type"] == "done")
    # done content must NOT carry the blockquote disclosure
    assert ">" not in done["content"] or "Incomplete" not in done["content"]
    # separate disclosure event must exist
    disclosures = [e for e in events if e["type"] == "verifier_disclosure"]
    assert len(disclosures) == 1
    d = disclosures[0]
    assert d["repaired"] is False
    assert "provenance" in d["checks_failed"]
    assert "Incomplete" in d["disclosure"]


@pytest.mark.asyncio
async def test_disclosure_event_after_done():
    """verifier_disclosure must be yielded AFTER the done event."""
    events = await _run("The stock trades at $42.00 today.")
    types = [e["type"] for e in events]
    done_idx = types.index("done")
    disc_idx = types.index("verifier_disclosure")
    assert disc_idx > done_idx


@pytest.mark.asyncio
async def test_no_figures_no_disclosure_event():
    """A turn with no numeric figures yields no verifier_disclosure event."""
    events = await _run("A purely qualitative take, no numbers here.")
    done = next(e for e in events if e["type"] == "done")
    assert done["content"] == "A purely qualitative take, no numbers here."
    assert not any(e["type"] == "verifier_disclosure" for e in events)


@pytest.mark.asyncio
async def test_failed_verification_stores_feedback_in_session_memory():
    """When verification fails and a conversation_id is set, feedback is persisted."""
    conv = MagicMock()
    conv.session_memory = {}
    conv.agent_slug = None
    db = _mock_db(conversation=conv)
    await _run("Revenue was $1.5B last quarter.", db=db, conversation_id=42)
    # session_memory should have verifier_feedback stored
    assert conv.session_memory is not None
    assert "verifier_feedback" in (conv.session_memory or {})
    db.commit.assert_called()


@pytest.mark.asyncio
async def test_passing_turn_no_feedback_stored():
    """A passing turn must not write verifier_feedback to session_memory."""
    conv = MagicMock()
    conv.session_memory = {}
    conv.agent_slug = None
    db = _mock_db(conversation=conv)
    await _run("A purely qualitative take, no numbers here.", db=db, conversation_id=42)
    stored = getattr(conv, "session_memory", {}) or {}
    assert "verifier_feedback" not in stored


@pytest.mark.asyncio
async def test_feedback_injected_into_next_turn_context():
    """Pending verifier_feedback in session_memory is prepended to context_messages."""
    feedback_msg = (
        "[VERIFIER] The previous answer was withheld. "
        "Failed checks: provenance. "
        "To resolve: call the appropriate market data tool."
    )
    conv = MagicMock()
    conv.session_memory = {"verifier_feedback": feedback_msg}
    conv.agent_slug = None
    db = _mock_db(conversation=conv)

    captured_api_messages = []

    async def fake_acompletion(**kwargs):
        captured_api_messages.extend(kwargs.get("messages", []))

        async def _gen():
            yield _make_chunk(content="ok")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db, conversation_id=42)
        async for _ in agent.stream_response([{"role": "user", "content": "hi"}]):
            pass

    # The feedback message must appear in the context sent to the LLM
    content_joined = " ".join(
        m.get("content", "")
        for m in captured_api_messages
        if isinstance(m.get("content"), str)
    )
    assert "[VERIFIER]" in content_joined
    # And it must have been cleared from session_memory after injection
    remaining = (
        (conv.session_memory or {})
        if not isinstance(conv.session_memory, MagicMock)
        else {}
    )
    # If session_memory was mutated back to a real dict (assignment), check it
    if isinstance(conv.session_memory, dict):
        assert "verifier_feedback" not in conv.session_memory


@pytest.mark.asyncio
async def test_disclosure_event_is_structured_and_deduplicated():
    """Multiple unverified figures produce deduplicated checks_failed and structured raw entries."""
    events = await _run(
        "Stock A is $14.18 (+10.8%), Stock B is $1,054 (+5.1%), Stock C is $14.18, "
        "Stock D is $20.00, Stock E is $30.00, Stock F is $40.00."
    )
    d = next(e for e in events if e["type"] == "verifier_disclosure")
    # checks_failed must be deduplicated (not repeated per figure)
    assert d["checks_failed"] == ["provenance"]
    assert d["total_claims"] == 8
    assert d["verified_count"] == 0
    # $14.18 appeared twice, so deduplicated unverified list has 7 entries
    assert d["unverified_count"] == 7
    raws = [u["raw"] for u in d["unverified"]]
    assert "$14.18" in raws
    assert "$1,054" in raws
    assert "10.8%" in raws
    # disclosure text is capped instead of dumping every failure verbatim
    assert "+3 more" in d["disclosure"]

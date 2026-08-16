import asyncio

import litellm
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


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


def _make_usage_chunk(prompt_tokens, completion_tokens, response_cost=None):
    """A realistic LiteLLM usage chunk: empty ``choices``, populated ``usage``.

    With ``stream_options={"include_usage": True}`` LiteLLM streams one final
    chunk whose ``choices`` is an empty array and whose ``usage`` holds the
    totals for the whole request.
    """
    chunk = MagicMock()
    chunk.choices = []
    chunk.usage = MagicMock(
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
    )
    chunk._hidden_params = {"response_cost": response_cost}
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


@pytest.mark.asyncio
async def test_stream_requests_usage_and_reports_tokens_and_cost():
    """Streaming must opt into usage and surface tokens + cost on the done event.

    Reproduces a real LiteLLM stream: content chunks (usage=None) followed by a
    usage-only chunk whose ``choices`` is empty. The empty-choices chunk must not
    crash the loop, and the totals must reach the done event.
    """
    captured_kwargs = {}

    async def fake_acompletion(**kwargs):
        captured_kwargs.update(kwargs)

        async def _gen():
            yield _make_chunk(content="Hello")
            yield _make_chunk(content=" world")
            yield _make_chunk(finish_reason="stop")  # real streams signal completion
            yield _make_usage_chunk(100, 20, response_cost=0.0042)

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    # 1. We opted into streamed usage.
    assert captured_kwargs.get("stream_options") == {"include_usage": True}
    assert captured_kwargs["timeout"] == 120.0
    assert captured_kwargs["num_retries"] == 0

    # 2. The empty-choices usage chunk did not crash the loop.
    assert not any(e["type"] == "error" for e in events), events

    # 3. Tokens + cost reached the done event.
    done = next(e for e in events if e["type"] == "done")
    assert done["usage"]["input_tokens"] == 100
    assert done["usage"]["output_tokens"] == 20
    assert done["usage"]["cost_usd"] == 0.0042


@pytest.mark.asyncio
async def test_stream_computes_cost_when_litellm_omits_it():
    """If LiteLLM doesn't attach response_cost, fall back to cost_per_token."""

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Hi")
            yield _make_chunk(finish_reason="stop")  # real streams signal completion
            yield _make_usage_chunk(200, 50, response_cost=None)

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ),
        patch(
            "app.lib.agent.harness.litellm.cost_per_token", return_value=(0.001, 0.002)
        ) as mock_cost,
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    done = next(e for e in events if e["type"] == "done")
    assert done["usage"]["cost_usd"] == pytest.approx(0.003)
    mock_cost.assert_called_once()
    _, kwargs = mock_cost.call_args
    assert kwargs["prompt_tokens"] == 200
    assert kwargs["completion_tokens"] == 50


@pytest.mark.asyncio
async def test_stream_yields_token_and_done():
    from app.lib.agent.harness import InvestmentAgent

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Hello")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = InvestmentAgent.__new__(InvestmentAgent)
        agent.user_id = 1
        agent.db = db
        agent.conversation_id = None
        agent.model = "anthropic/claude-sonnet-4-6"
        agent.system_prompt = "You are helpful."
        agent.skill_manager = MagicMock()
        agent.skill_manager.get_skills_for_prompt.return_value = ""
        from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

        agent.config = DEFAULT_HARNESS_CONFIG

        from app.lib.agent.tool_registry import ToolRegistry
        from app.lib.agent.tool_protocol import ToolContext

        agent.registry = ToolRegistry()
        agent.tool_context = ToolContext(db=db, user_id=1)

        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "token" in types
    assert "done" in types
    assert any(e["content"] == "Hello" for e in events if e["type"] == "token")


@pytest.mark.asyncio
async def test_agent_stops_after_max_iterations():
    """Agent loop should stop after max_iterations even if model keeps calling tools."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

    call_count = 0

    async def fake_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        tc = MagicMock()
        tc.index = 0
        tc.id = f"call_{call_count}"
        tc.function = MagicMock()
        tc.function.name = "get_quote"
        tc.function.arguments = '{"symbol":"AAPL"}'

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = InvestmentAgent.__new__(InvestmentAgent)
        agent.user_id = 1
        agent.db = db
        agent.conversation_id = None
        agent.model = "anthropic/claude-sonnet-4-6"
        agent.system_prompt = "You are helpful."
        agent.skill_manager = MagicMock()
        agent.skill_manager.get_skills_for_prompt.return_value = ""
        from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

        agent.config = DEFAULT_HARNESS_CONFIG

        from app.lib.agent.tool_registry import ToolRegistry
        from app.lib.agent.tool_protocol import (
            Tool,
            ToolContext,
            ToolClassification,
            ToolResult,
        )

        registry = ToolRegistry()

        async def mock_get_quote(input, ctx):
            return ToolResult(output={"price": 150})

        registry.register(
            Tool(
                name="get_quote",
                description="Get quote",
                input_schema={
                    "type": "object",
                    "properties": {"symbol": {"type": "string"}},
                },
                classification=ToolClassification.READ,
                handler=mock_get_quote,
            )
        )
        agent.registry = registry
        agent.tool_context = ToolContext(db=db, user_id=1)

        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    assert call_count <= DEFAULT_HARNESS_CONFIG.max_iterations
    error_events = [e for e in events if e["type"] == "error"]
    assert any("iteration limit" in e["message"].lower() for e in error_events)


@pytest.mark.asyncio
async def test_stream_surfaces_error_on_empty_completion():
    """A starved completion — no content, no tool calls, nothing raised — must
    surface as an error, not a silent ``done``.

    Regression for #213: when API credits run out mid-turn the provider can end
    the stream with nothing (usage acknowledged, zero content). Raised provider
    errors are already surfaced by the ``except`` around the stream; the gap is
    the *non-raising* starved stream, which fell through to an empty ``done``
    indistinguishable from a real completion ("can't tell a completed turn from
    a starved one"). The turn must end in a visible error state instead.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            # Provider produced no content and no tool calls before the stream ended.
            yield _make_usage_chunk(12, 0, response_cost=0.0)

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "incomplete" in types, (
        f"starved completion must fail closed as a typed incomplete event, got {types}"
    )
    assert "done" not in types, f"starved turn must not masquerade as a done: {events}"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_finish_length_prose():
    """A truncated prose response (finish_reason=length) must not masquerade as done.

    Regression for #230 / C117: the provider hit the output cap and returned
    finish_reason=length mid-answer, but the harness emitted an ordinary ``done``
    and the truncated text was persisted as complete. A non-success terminal
    finish reason must fail closed — a typed ``incomplete`` event, never ``done``.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Here is the first half of a long ")
            yield _make_chunk(finish_reason="length")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"truncated turn must not emit done: {events}"
    incomplete = [e for e in events if e["type"] == "incomplete"]
    assert incomplete, f"expected a typed incomplete event, got {types}"
    assert incomplete[0]["reason"] == "length"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_malformed_tool_arguments():
    """Truncated/invalid tool-call JSON must not become an empty {} call.

    Regression for #230 / C117: a partially streamed save_view call failed JSON
    parsing and was silently coerced to input={}, which became an empty WRITE
    and a doomed pending approval. Malformed arguments must fail closed — a typed
    ``malformed`` event, never a tool_call with empty input.
    """
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult

    async def mock_get_quote(input, ctx):
        return ToolResult(output={"price": 150})

    async def fake_acompletion(**kwargs):
        tc = MagicMock()
        tc.index = 0
        tc.id = "call_1"
        tc.function = MagicMock()
        tc.function.name = "get_quote"
        tc.function.arguments = '{"symbol": "AAP'  # truncated — invalid JSON

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        agent.registry.register(
            Tool(
                name="get_quote",
                description="Get quote",
                input_schema={
                    "type": "object",
                    "properties": {"symbol": {"type": "string"}},
                },
                classification=ToolClassification.READ,
                handler=mock_get_quote,
            )
        )
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"malformed turn must not emit done: {types}"
    assert not any(e["type"] == "tool_call" for e in events), (
        f"malformed args must not produce a tool_call: {events}"
    )
    malformed = [e for e in events if e["type"] == "malformed"]
    assert malformed, f"expected a typed malformed event, got {types}"
    assert malformed[0]["reason"] == "tool_arguments"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_content_filter():
    """A content_filter finish_reason must not masquerade as done.

    Regression for #230: the provider blocked/filtered the response
    (finish_reason=content_filter) and returned partial prose, but the harness
    emitted an ordinary ``done`` and persisted the censored text as a complete
    answer. Only a clean completion (stop / EOF) may yield ``done``; every other
    terminal finish reason fails closed with a typed ``incomplete`` event.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Partial answer before the filter tripped ")
            yield _make_chunk(finish_reason="content_filter")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"filtered turn must not emit done: {events}"
    incomplete = [e for e in events if e["type"] == "incomplete"]
    assert incomplete, f"expected a typed incomplete event, got {types}"
    assert incomplete[0]["reason"] == "content_filter"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_unknown_finish_reason():
    """An unrecognized (native/provider-specific) finish_reason fails closed.

    Regression for #230: the done-path allowlists only clean completions
    (``stop`` / EOF). A finish_reason the harness does not recognize — a native
    provider value, a malformed native tool-call marker, or anything new — must
    not be trusted as a real answer; it fails closed with a typed ``incomplete``
    event carrying the raw reason, never an ordinary ``done``.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Some text that ended for an unknown reason ")
            yield _make_chunk(finish_reason="MALFORMED_FUNCTION_CALL")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"unknown-reason turn must not emit done: {events}"
    incomplete = [e for e in events if e["type"] == "incomplete"]
    assert incomplete, f"expected a typed incomplete event, got {types}"
    assert incomplete[0]["reason"] == "MALFORMED_FUNCTION_CALL"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_missing_required_tool_arg():
    """Valid-JSON tool args missing a required field must fail closed.

    Regression for #230 / C117: truncation can yield arguments that parse as a
    dict yet drop a required field — e.g. a save_view with a name but no content,
    the empty-WRITE class. Slice 2 only rejects non-dict args; a dict missing a
    field the tool declares ``required`` must also fail closed *before* dispatch —
    a typed ``malformed`` event, never a tool_call and never a handler run.
    """
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult

    dispatched = []

    async def mock_save_view(input, ctx):
        dispatched.append(input)
        return ToolResult(output={"ok": True})

    async def fake_acompletion(**kwargs):
        tc = MagicMock()
        tc.index = 0
        tc.id = "call_1"
        tc.function = MagicMock()
        tc.function.name = "save_view"
        # Valid JSON dict, but the required "content" field is absent.
        tc.function.arguments = '{"name": "My View"}'

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        agent.registry.register(
            Tool(
                name="save_view",
                description="Save a view",
                input_schema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["name", "content"],
                },
                classification=ToolClassification.READ,
                handler=mock_save_view,
            )
        )
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"missing-arg turn must not emit done: {types}"
    assert not any(e["type"] == "tool_call" for e in events), (
        f"missing required arg must not produce a tool_call: {events}"
    )
    assert not dispatched, (
        f"handler must not run on a missing required arg: {dispatched}"
    )
    malformed = [e for e in events if e["type"] == "malformed"]
    assert malformed, f"expected a typed malformed event, got {types}"
    assert malformed[0]["reason"] == "missing_required_args"


@pytest.mark.asyncio
async def test_stream_fails_closed_on_schema_invalid_tool_arg():
    """Tool args that satisfy required-presence but violate a field's type
    must fail closed before permission resolution.

    Regression for #230 / C117: the earlier slices only reject non-dict args and
    absent required fields. A dict with every required field present but the
    wrong *type* — e.g. ``name`` as an integer where the schema declares a
    string — must also fail closed with a typed ``malformed`` event, never a
    tool_call and never a handler run.
    """
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult

    dispatched = []

    async def mock_save_view(input, ctx):
        dispatched.append(input)
        return ToolResult(output={"ok": True})

    async def fake_acompletion(**kwargs):
        tc = MagicMock()
        tc.index = 0
        tc.id = "call_1"
        tc.function = MagicMock()
        tc.function.name = "save_view"
        # Every required field present, but ``name`` is an int, not a string.
        tc.function.arguments = '{"name": 123, "content": "body"}'

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        agent.registry.register(
            Tool(
                name="save_view",
                description="Save a view",
                input_schema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["name", "content"],
                },
                classification=ToolClassification.READ,
                handler=mock_save_view,
            )
        )
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"schema-invalid turn must not emit done: {types}"
    assert not any(e["type"] == "tool_call" for e in events), (
        f"schema-invalid arg must not produce a tool_call: {events}"
    )
    assert not dispatched, f"handler must not run on a schema-invalid arg: {dispatched}"
    malformed = [e for e in events if e["type"] == "malformed"]
    assert malformed, f"expected a typed malformed event, got {types}"
    assert malformed[0]["reason"] == "schema_invalid"


def test_harness_loads_permissions_from_config():
    """InvestmentAgent should load permissions_config from config_manager."""
    from app.lib.agent.harness import InvestmentAgent

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    fake_config = {"permissions": {"deny": ["get_quote"]}, "fmp_api_key": "x"}

    with patch("app.lib.config_manager.config_manager") as mock_cm:
        mock_cm.get_all.return_value = fake_config
        agent = InvestmentAgent(user_id=1, db=db)

    assert agent.config.permissions_config == fake_config


class _CancellingStream:
    """A provider stream that yields one token, then simulates task
    cancellation on the next pull (client disconnect mid-stream)."""

    def __init__(self):
        self.closed = False
        self._yielded = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._yielded:
            self._yielded = True
            return _make_chunk(content="partial ")
        raise asyncio.CancelledError()

    async def aclose(self):
        self.closed = True


@pytest.mark.asyncio
async def test_stream_cancellation_finalizes_and_closes_provider_stream(
    tmp_path, monkeypatch
):
    """A cancelled turn must close the provider stream, write a terminal audit
    entry, and re-raise — never swallow the cancellation or claim success.

    Regression for #230: ``asyncio.CancelledError`` is a ``BaseException`` and
    slips past the harness's ``except Exception``. Without a dedicated handler
    the provider stream leaks and the turn vanishes from telemetry (no
    ``turn_end``). Cancellation must finalize the turn as incomplete.
    """
    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))

    stream = _CancellingStream()

    async def fake_acompletion(**kwargs):
        return stream

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        agent.conversation_id = 777  # so the turn logger writes an audit file

        events = []
        with pytest.raises(asyncio.CancelledError):
            async for event in agent.stream_response(
                [{"role": "user", "content": "hi"}]
            ):
                events.append(event)

    # Never claims success on a cancelled turn.
    assert "done" not in [e["type"] for e in events]
    # The provider stream is closed, not leaked.
    assert stream.closed, "cancelled turn must close the provider stream"
    # A terminal audit entry is written so the turn does not vanish.
    from app.lib.agent.turn_logger import read_log

    entries = read_log(777, log_dir=tmp_path)
    assert any(e.get("event") == "turn_end" for e in entries), (
        f"cancelled turn must write a terminal turn_end entry, got {entries}"
    )


@pytest.mark.asyncio
async def test_stream_fails_closed_on_clean_eof_without_finish_reason():
    """A stream that ends with partial text but no terminal finish_reason must
    not masquerade as done.

    Regression for #230: a provider stream can close cleanly (EOF) after
    emitting text without ever setting a finish_reason. Treating ``None`` as a
    clean reason let that partial text through as an ordinary ``done``. A missing
    terminal reason is not an accepted completion — fail closed with a typed
    ``incomplete`` event.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            # Text, then the stream just ends — no finish_reason ever set.
            yield _make_chunk(content="An answer cut off at EOF ")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"clean-EOF turn must not emit done: {events}"
    incomplete = [e for e in events if e["type"] == "incomplete"]
    assert incomplete, f"expected a typed incomplete event, got {types}"
    assert incomplete[0]["reason"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["function_call", "MALFORMED_FUNCTION_CALL", "wat"])
async def test_stream_fails_closed_on_other_non_clean_finish_reasons(reason):
    """The finish-reason policy: only ``stop`` completes. Legacy ``function_call``,
    provider-native malformed markers, and unknown values all fail closed as
    ``incomplete`` — never ``done`` (#230)."""

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="partial ")
            yield _make_chunk(finish_reason=reason)

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"{reason} must not emit done: {events}"
    incomplete = [e for e in events if e["type"] == "incomplete"]
    assert incomplete and incomplete[0]["reason"] == reason


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (litellm.RateLimitError("limited", "test", "model"), "rate-limit"),
        (litellm.Timeout("timed out", "model", "test"), "timeout"),
        (litellm.APIConnectionError("offline", "test", "model"), "connection"),
        (litellm.ServiceUnavailableError("down", "test", "model"), "5xx"),
        (litellm.AuthenticationError("bad key", "test", "model"), "auth/config"),
        (
            litellm.ContextWindowExceededError("too large", "model", "test"),
            "context-overflow",
        ),
        (asyncio.CancelledError(), "cancellation"),
        (
            litellm.APIResponseValidationError("bad response", "test", "model"),
            "malformed",
        ),
    ],
)
def test_classifies_llm_failure_classes(error, expected):
    from app.lib.agent.llm_retry import classify_failure

    assert classify_failure(error).value == expected


@pytest.mark.asyncio
async def test_stream_retries_retryable_pre_response_failure(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_COUNT", "2")
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise litellm.APIConnectionError("offline", "test", "model")

        async def _gen():
            yield _make_chunk(content="recovered")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ),
        patch("app.lib.agent.llm_retry.asyncio.sleep", new_callable=AsyncMock),
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert calls == 2
    assert any(event["type"] == "done" for event in events)


@pytest.mark.asyncio
async def test_stream_honors_retry_after(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_COUNT", "1")
    monkeypatch.setenv("LLM_RETRY_MAX_BACKOFF_SECONDS", "10")
    calls = 0
    response = MagicMock()
    response.headers = {"retry-after": "3"}

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise litellm.RateLimitError("limited", "test", "model", response=response)

        async def _gen():
            yield _make_chunk(content="ok")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ),
        patch(
            "app.lib.agent.llm_retry.asyncio.sleep", new_callable=AsyncMock
        ) as mock_sleep,
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    mock_sleep.assert_awaited_once_with(3.0)
    assert any(event["type"] == "done" for event in events)


@pytest.mark.asyncio
async def test_stream_stops_after_retry_exhaustion(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_COUNT", "2")
    failure = litellm.APIConnectionError("offline", "test", "model")
    mock_call = AsyncMock(side_effect=failure)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch("app.lib.agent.harness.litellm.acompletion", mock_call),
        patch("app.lib.agent.llm_retry.asyncio.sleep", new_callable=AsyncMock),
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert mock_call.await_count == 3
    assert events[-1]["type"] == "error"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        litellm.AuthenticationError("bad key", "test", "model"),
        litellm.InvalidRequestError("invalid", "model", "test"),
        litellm.PermissionDeniedError("forbidden", "test", "model", MagicMock()),
        litellm.JSONSchemaValidationError("model", "test", "raw", "schema"),
        litellm.ContentPolicyViolationError("filtered", "model", "test"),
    ],
)
async def test_stream_does_not_retry_non_retryable_failure(monkeypatch, failure):
    monkeypatch.setenv("LLM_RETRY_COUNT", "5")
    mock_call = AsyncMock(side_effect=failure)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.lib.agent.harness.litellm.acompletion", mock_call):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert mock_call.await_count == 1
    assert events[-1]["type"] == "error"


@pytest.mark.asyncio
async def test_stream_timeout_is_bounded_and_not_retried_when_disabled(monkeypatch):
    monkeypatch.setenv("LLM_CONNECTION_TIMEOUT_SECONDS", "0.01")
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "0.02")
    monkeypatch.setenv("LLM_RETRY_COUNT", "0")
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1

        async def _gen():
            await asyncio.sleep(60)
            yield _make_chunk(content="late")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert calls == 1
    assert events[-1]["type"] == "error"
    assert "timeout" in events[-1]["message"].lower()


@pytest.mark.asyncio
async def test_stream_cancellation_is_never_retried(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_COUNT", "5")
    stream = _CancellingStream()
    mock_call = AsyncMock(return_value=stream)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.lib.agent.harness.litellm.acompletion", mock_call):
        with pytest.raises(asyncio.CancelledError):
            async for _ in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            ):
                pass

    assert mock_call.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fragment", ["text", "tool_call"])
async def test_stream_failure_after_fragment_is_incomplete_without_restart(
    monkeypatch, fragment
):
    monkeypatch.setenv("LLM_RETRY_COUNT", "5")
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1

        async def _gen():
            if fragment == "text":
                yield _make_chunk(content="partial")
            else:
                tool_call = MagicMock()
                tool_call.index = 0
                tool_call.id = "call-1"
                tool_call.function.name = "get_quote"
                tool_call.function.arguments = '{"symbol":"AAP'
                yield _make_chunk(tool_calls=[tool_call])
            raise litellm.APIConnectionError("dropped", "test", "model")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert calls == 1
    assert events[-1]["type"] == "incomplete"
    assert events[-1]["reason"] == "connection"
    assert not any(event["type"] == "done" for event in events)


@pytest.mark.asyncio
async def test_llm_circuit_breaker_caps_retry_attempts(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_COUNT", "10")
    failure = litellm.APIConnectionError("offline", "test", "model")
    mock_call = AsyncMock(side_effect=failure)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch("app.lib.agent.harness.litellm.acompletion", mock_call),
        patch("app.lib.agent.llm_retry.asyncio.sleep", new_callable=AsyncMock),
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert mock_call.await_count == 3
    assert events[-1]["type"] == "error"


@pytest.mark.asyncio
async def test_memory_fact_extraction_applies_timeout_and_disables_litellm_retries(
    monkeypatch,
):
    from app.lib.agent.harness import extract_memory_facts

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "11")
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "[]"
    captured_kwargs = {}

    async def fake_acompletion(**kwargs):
        captured_kwargs.update(kwargs)
        return mock_response

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        assert await extract_memory_facts("content", 1) == []

    assert captured_kwargs["timeout"] == 11.0
    assert captured_kwargs["num_retries"] == 0


@pytest.mark.asyncio
async def test_stream_connection_timeout_is_distinct_from_overall_timeout(monkeypatch):
    monkeypatch.setenv("LLM_CONNECTION_TIMEOUT_SECONDS", "0.01")
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("LLM_RETRY_COUNT", "0")

    async def fake_acompletion(**kwargs):
        await asyncio.sleep(60)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert events[-1] == {
        "type": "error",
        "message": "LLM request failed (timeout).",
    }


@pytest.mark.asyncio
async def test_stream_overall_timeout_after_data_is_incomplete_without_restart(
    monkeypatch,
):
    monkeypatch.setenv("LLM_CONNECTION_TIMEOUT_SECONDS", "0.5")
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "0.02")
    monkeypatch.setenv("LLM_RETRY_COUNT", "5")
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1

        async def _gen():
            yield _make_chunk(content="partial")
            await asyncio.sleep(60)

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [
            event
            async for event in _build_agent(db).stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert calls == 1
    assert events[-1] == {
        "type": "incomplete",
        "reason": "timeout",
        "content": "partial",
    }


@pytest.mark.asyncio
async def test_stream_writes_safe_structured_attempt_log(tmp_path, monkeypatch):
    from app.lib.agent.turn_logger import read_log

    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_RETRY_COUNT", "1")
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise litellm.APIConnectionError("secret-api-key", "test", "model")

        async def _gen():
            yield _make_chunk(content="ok")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with (
        patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ),
        patch("app.lib.agent.llm_retry.asyncio.sleep", new_callable=AsyncMock),
        patch(
            "app.lib.agent.turn_logger.TurnLogger._read_config_level",
            return_value=True,
        ),
    ):
        agent = _build_agent(db)
        agent.conversation_id = 778
        events = [
            event
            async for event in agent.stream_response(
                [{"role": "user", "content": "hi"}]
            )
        ]

    assert any(event["type"] == "done" for event in events)
    entries = read_log(778, log_dir=tmp_path)
    attempts = [
        entry
        for entry in entries
        if entry.get("event") == "context_event" and entry.get("kind") == "llm_attempt"
    ]
    retry = next(entry for entry in attempts if entry["outcome"] == "retrying")
    assert retry["attempt"] == 1
    assert retry["failure_class"] == "connection"
    assert retry["backoff_seconds"] is not None
    assert retry["data_started"] is False
    assert "secret-api-key" not in str(attempts)

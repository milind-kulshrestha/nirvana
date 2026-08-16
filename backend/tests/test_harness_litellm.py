import asyncio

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


def test_ordinary_completion_omits_output_cap_when_provider_allows_it():
    db = MagicMock()
    agent = _build_agent(db)
    agent.model = "gpt-4o"

    kwargs = agent._build_litellm_kwargs(
        [{"role": "user", "content": "hi"}],
        [],
    )

    assert "max_tokens" not in kwargs
    assert "max_completion_tokens" not in kwargs


def test_anthropic_completion_uses_model_metadata_output_limit():
    db = MagicMock()
    agent = _build_agent(db)

    with patch(
        "app.lib.agent.harness.litellm.get_max_tokens", return_value=64_000
    ) as get_max_tokens:
        kwargs = agent._build_litellm_kwargs(
            [{"role": "user", "content": "hi"}],
            [],
        )

    assert kwargs["max_tokens"] == 64_000
    assert "max_completion_tokens" not in kwargs
    get_max_tokens.assert_called_once_with("anthropic/claude-sonnet-4-6")


def test_anthropic_completion_fails_when_output_metadata_is_missing():
    db = MagicMock()
    agent = _build_agent(db)

    with patch("app.lib.agent.harness.litellm.get_max_tokens", return_value=None):
        with pytest.raises(ValueError, match="output-token metadata"):
            agent._build_litellm_kwargs(
                [{"role": "user", "content": "hi"}],
                [],
            )


@pytest.mark.asyncio
async def test_memory_fact_extraction_keeps_bounded_output_limit():
    from app.lib.agent.harness import extract_memory_facts

    response = MagicMock()
    response.choices = [MagicMock()]
    response.choices[0].message.content = "[]"

    with (
        patch("app.lib.agent.harness.settings") as mocked_settings,
        patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=response,
        ) as completion,
    ):
        mocked_settings.ANTHROPIC_API_KEY = "test-key"
        await extract_memory_facts("content", user_id=1)

    assert completion.await_args.kwargs["max_tokens"] == 500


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

    captured_kwargs = {}

    async def fake_acompletion(**kwargs):
        captured_kwargs.update(kwargs)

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
        agent.model = "gpt-4o"
        events = []
        async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
            events.append(event)

    assert "max_tokens" not in captured_kwargs
    assert "max_completion_tokens" not in captured_kwargs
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


# ---------------------------------------------------------------------------
# LiteLLM dependency compatibility suite (issue #238)
#
# LiteLLM is now an exact-pinned dependency (see ``backend/requirements.txt``
# and ``app.lib.diagnostics``). These tests are the compatibility matrix that
# guards the contract between LiteLLM's streamed chunk shapes and the harness
# stream loop (``harness.py:441-475``). They must pass against the pinned
# version; any LiteLLM upgrade PR must keep them green. The matrix mirrors the
# chunk shapes the loop already consumes: usage-only chunks with empty
# ``choices``, ``_hidden_params.response_cost``, terminal + native finish
# reasons, text streaming, mid-stream empty choices, fragmented parallel tool
# calls, and representative exception classes.
# ---------------------------------------------------------------------------


def _make_empty_choices_chunk():
    """A mid-stream chunk with no choices and no usage — must be skipped, not
    crash the loop (distinct from the final usage chunk, which also has empty
    choices but carries ``usage``)."""
    chunk = MagicMock()
    chunk.choices = []
    chunk.usage = None
    chunk._hidden_params = {}
    return chunk


def _make_tool_fragment(index, call_id="", name="", arguments=""):
    """One streamed tool-call delta fragment (a single chunk may carry several)."""
    tc = MagicMock()
    tc.index = index
    tc.id = call_id or None
    tc.function = MagicMock()
    tc.function.name = name or None
    tc.function.arguments = arguments or None
    return tc


# Each scenario: (id, chunks, expected). ``expected`` keys:
#   done=True -> assert a done event with content (+ optional usage/cost)
#   incomplete=True -> assert an incomplete event with reason
_COMPAT_STREAM_SCENARIOS = [
    (
        "usage_only_empty_choices",
        [
            _make_chunk(content="Hi"),
            _make_chunk(finish_reason="stop"),
            _make_usage_chunk(100, 20, response_cost=0.0042),
        ],
        {
            "done": True,
            "content": "Hi",
            "input_tokens": 100,
            "output_tokens": 20,
            "cost_usd": 0.0042,
        },
    ),
    (
        "response_cost_zero_is_preserved",
        [
            _make_chunk(content="Hi"),
            _make_chunk(finish_reason="stop"),
            _make_usage_chunk(10, 5, response_cost=0.0),
        ],
        {"done": True, "content": "Hi", "cost_usd": 0.0},
    ),
    (
        "text_streaming_concatenated",
        [
            _make_chunk(content="Hello"),
            _make_chunk(content=" world"),
            _make_chunk(content="!"),
            _make_chunk(finish_reason="stop"),
        ],
        {"done": True, "content": "Hello world!"},
    ),
    (
        "empty_choices_midstream_skipped",
        [
            _make_chunk(content="Hi"),
            _make_empty_choices_chunk(),
            _make_chunk(content=" there"),
            _make_chunk(finish_reason="stop"),
        ],
        {"done": True, "content": "Hi there"},
    ),
    (
        "terminal_finish_stop_completes",
        [_make_chunk(content="ok"), _make_chunk(finish_reason="stop")],
        {"done": True, "content": "ok"},
    ),
    (
        "terminal_finish_length_fails_closed",
        [_make_chunk(content="cut off"), _make_chunk(finish_reason="length")],
        {"incomplete": True, "reason": "length"},
    ),
    (
        "native_finish_end_turn_fails_closed",
        [_make_chunk(content="cut off"), _make_chunk(finish_reason="end_turn")],
        {"incomplete": True, "reason": "end_turn"},
    ),
    (
        "native_finish_malformed_marker_fails_closed",
        [_make_chunk(content="cut off"), _make_chunk(finish_reason="MALFORMED_FUNCTION_CALL")],
        {"incomplete": True, "reason": "MALFORMED_FUNCTION_CALL"},
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario, chunks, expected",
    _COMPAT_STREAM_SCENARIOS,
    ids=[s[0] for s in _COMPAT_STREAM_SCENARIOS],
)
async def test_compat_stream_chunk_matrix(scenario, chunks, expected):
    """The LiteLLM chunk-shape compatibility matrix (#238).

    Each scenario feeds the harness a sequence of LiteLLM-shaped chunks and
    asserts the stream loop's response-boundary contract holds: only a clean
    ``stop`` completes as ``done``; usage-only/empty-choices chunks do not
    crash; ``_hidden_params.response_cost`` reaches the done event; text
    streaming concatenates; non-clean terminal and native finish reasons fail
    closed as typed ``incomplete``.
    """

    async def fake_acompletion(**kwargs):
        async def _gen():
            for c in chunks:
                yield c

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = [
            e async for e in agent.stream_response([{"role": "user", "content": "hi"}])
        ]

    types = [e["type"] for e in events]
    assert "error" not in types, f"{scenario}: loop crashed: {events}"

    if expected.get("done"):
        done = next(e for e in events if e["type"] == "done")
        assert done["content"] == expected["content"], f"{scenario}: {done}"
        if "input_tokens" in expected:
            assert done["usage"]["input_tokens"] == expected["input_tokens"], scenario
            assert done["usage"]["output_tokens"] == expected["output_tokens"], scenario
        if "cost_usd" in expected:
            assert done["usage"]["cost_usd"] == expected["cost_usd"], scenario
    if expected.get("incomplete"):
        inc = next(e for e in events if e["type"] == "incomplete")
        assert inc["reason"] == expected["reason"], f"{scenario}: {inc}"


@pytest.mark.asyncio
async def test_compat_fragmented_parallel_tool_calls_reassemble():
    """Two parallel tool calls fragmented across multiple chunks must reassemble
    by ``index`` into two complete calls with correct id/name/arguments (#238).

    LiteLLM streams parallel tool calls as deltas keyed by ``index``; the id and
    function name arrive on the first fragment for that index and are empty on
    continuations, while ``arguments`` accumulates across fragments. The harness
    reassembly (``harness.py:458-475``) must produce two distinct calls.
    """
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult

    # Fragment 1: both calls open — ids, names, and the first argument shard.
    # Fragment 2: both calls continue — no id/name, the rest of the arguments.
    tc0a = _make_tool_fragment(0, call_id="call_0", name="get_quote", arguments='{"symbol":"AAP')
    tc1a = _make_tool_fragment(1, call_id="call_1", name="get_news", arguments='{"symbol":"TSL')
    tc0b = _make_tool_fragment(0, arguments='L"}')
    tc1b = _make_tool_fragment(1, arguments='A"}')

    calls = {"n": 0}

    async def fake_acompletion(**kwargs):
        calls["n"] += 1

        async def _gen():
            if calls["n"] == 1:
                yield _make_chunk(tool_calls=[tc0a, tc1a])
                yield _make_chunk(tool_calls=[tc0b, tc1b])
                yield _make_chunk(finish_reason="tool_calls")
            else:
                yield _make_chunk(content="Done after tools")
                yield _make_chunk(finish_reason="stop")

        return _gen()

    async def mock_get_quote(input, ctx):
        return ToolResult(output={"price": 150})

    async def mock_get_news(input, ctx):
        return ToolResult(output={"items": []})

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
                    "required": ["symbol"],
                },
                classification=ToolClassification.READ,
                handler=mock_get_quote,
            )
        )
        agent.registry.register(
            Tool(
                name="get_news",
                description="Get news",
                input_schema={
                    "type": "object",
                    "properties": {"symbol": {"type": "string"}},
                    "required": ["symbol"],
                },
                classification=ToolClassification.READ,
                handler=mock_get_news,
            )
        )
        events = [
            e async for e in agent.stream_response([{"role": "user", "content": "hi"}])
        ]

    tool_calls = [e for e in events if e["type"] == "tool_call"]
    assert len(tool_calls) == 2, f"expected 2 reassembled calls, got {tool_calls}"
    by_tool = {e["tool"]: e["input"] for e in tool_calls}
    assert by_tool == {"get_quote": {"symbol": "AAPL"}, "get_news": {"symbol": "TSLA"}}, (
        f"fragmented args must reassemble per index: {by_tool}"
    )
    ids = {e["tool"]: e["tool_use_id"] for e in tool_calls}
    assert ids == {"get_quote": "call_0", "get_news": "call_1"}, ids


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc_name",
    [
        "AuthenticationError",
        "BadRequestError",
        "RateLimitError",
        "Timeout",
        "APIConnectionError",
        "InternalServerError",
        "ContextWindowExceededError",
    ],
)
async def test_compat_representative_exceptions_surface_as_error(exc_name):
    """Representative LiteLLM exception classes must surface as a typed error
    event, never crash the stream loop (#238).

    ``ContextWindowExceededError`` exercises the overflow-retry path (it
    exhausts ``max_overflow_retries`` then errors); the rest hit the generic
    ``except Exception`` branch. Every representative provider failure class
    must end the turn visibly.
    """
    import litellm

    exc_cls = getattr(litellm, exc_name)
    exc = exc_cls("compat-matrix probe", model="claude", llm_provider="anthropic")

    async def fake_acompletion(**kwargs):
        raise exc

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db)
        events = [
            e async for e in agent.stream_response([{"role": "user", "content": "hi"}])
        ]

    assert any(e["type"] == "error" for e in events), (
        f"{exc_name} must surface as an error event, got {[e['type'] for e in events]}"
    )
    assert not any(e["type"] == "done" for e in events), (
        f"{exc_name} must not masquerade as done: {events}"
    )


# ---------------------------------------------------------------------------
# Pin verification + resolved-version diagnostic (#238)
# ---------------------------------------------------------------------------


def test_installed_litellm_matches_pinned_version():
    """The installed LiteLLM must equal the reviewed pin — no floating range."""
    import importlib.metadata as md

    from app.lib.diagnostics import PINNED_LITELLM_VERSION

    assert md.version("litellm") == PINNED_LITELLM_VERSION


def test_requirements_litellm_pin_matches_diagnostics_constant():
    """requirements.txt and the diagnostics constant must agree on the exact pin
    so local, CI, Docker, and the Tauri sidecar all resolve one version."""
    from pathlib import Path

    from app.lib.diagnostics import PINNED_LITELLM_VERSION

    req = Path(__file__).resolve().parents[1] / "requirements.txt"
    line = next(
        l for l in req.read_text().splitlines() if l.strip().startswith("litellm")
    )
    spec = line.split("#", 1)[0].strip()
    assert spec == f"litellm=={PINNED_LITELLM_VERSION}", (
        f"requirements.txt litellm pin drifted from constant: {line!r}"
    )
    assert ">=" not in spec and "latest" not in spec.lower(), (
        f"litellm must be exact-pinned, not floating: {line!r}"
    )


def test_litellm_version_diagnostics_matches_pin_and_has_no_secrets():
    """The resolved-version diagnostic reports the pin + installed version only."""
    import importlib.metadata as md

    from app.lib.diagnostics import PINNED_LITELLM_VERSION, litellm_version_diagnostics

    diag = litellm_version_diagnostics()
    assert set(diag.keys()) == {"pinned", "resolved", "matches_pin"}
    assert diag["pinned"] == PINNED_LITELLM_VERSION == "1.89.0"
    assert diag["resolved"] == md.version("litellm")
    assert diag["matches_pin"] is True


def test_diagnostics_versions_endpoint_reports_litellm_without_secrets():
    """GET /api/diagnostics/versions reports the resolved LiteLLM version and
    nothing else — no config keys, no secret values (#238)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routes.diagnostics import router

    app = FastAPI()
    app.include_router(router, prefix="/api/diagnostics")
    client = TestClient(app)

    res = client.get("/api/diagnostics/versions")
    assert res.status_code == 200
    data = res.json()
    assert set(data.keys()) == {"litellm"}, f"no extra fields: {data.keys()}"
    block = data["litellm"]
    assert set(block.keys()) == {"pinned", "resolved", "matches_pin"}
    assert block["matches_pin"] is True
    assert block["resolved"] == block["pinned"]

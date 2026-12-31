"""AI agent harness using LiteLLM for multi-provider streaming.

Port of Dexter's scratchpad-backed context management architecture.
"""

import asyncio
from contextlib import aclosing
import json
import re
import logging
import os
import time
from typing import AsyncGenerator

import jsonschema
import litellm
from sqlalchemy.orm import Session

from app.config import settings
from app.lib.agent.breaker_box import BreakerBox
from app.lib.agent.config import DEFAULT_HARNESS_CONFIG, HarnessConfig
from app.lib.agent.llm_retry import (
    FailureClass,
    classify_failure,
    log_attempt,
    nonstream_completion_with_retry,
    should_retry,
    stream_chunks_with_timeouts,
    user_message,
    wait_before_retry,
)
from app.lib.agent.prompts import (
    system_layer,
    session_layer,
    persona_layer,
    user_layer,
    build_iteration_prompt,
)
from app.lib.agent.scratchpad import Scratchpad, extract_query_arg
from app.lib.agent import result_store
from app.lib.agent.claims_verifier import (
    build_verification_summary,
    verify_analysis,
)
from app.lib.agent.numeric_claims import _extract_numeric_artifact
from app.lib.agent.builtin_tools import build_builtin_registry, resolve_activity_text
from app.lib.agent.tool_protocol import MutationTrigger, ToolClassification, ToolContext
from app.lib.agent.tool_executor import execute_tool, execute_tool_batch
from app.lib.agent.permissions import (
    Allow,
    Ask,
    Deny,
    effective_classification,
    resolve as resolve_permission,
)
from app.lib.agent.pre_mutation_rules import evaluate_pre_mutation_rules
from app.lib.agent.tool_adapter import (
    anthropic_tools_to_openai,
    convert_messages_to_openai,
)
from app.lib.agent.models import (
    DEFAULT_MODEL,
    LEGACY_BUILTINS,
    MEMORY_EXTRACTION_MODEL,
    cost_per_token,
    get_model_ids,
    get_model_registry,
)
from app.lib.agent.turn_logger import TurnLogger
from app.lib.agent.memory_extraction import (
    MemoryExtractionKind,
    MemoryExtractionOutcome,
    MemoryExtractionResult,
    fill_cost_fallback,
    record_memory_telemetry,
    validate_long_term_facts,
)
from app.lib.mcp.bridge import assemble_mcp_tools
from app.models.memory_fact import MemoryFact
from app.models.user import User

logger = logging.getLogger(__name__)

# Finish reasons that mark a trustworthy, complete answer on the no-tool-calls
# path. Only these may be emitted as ``done`` and persisted as complete: a
# natural stop, or a clean EOF where the provider set no reason (``None``).
# Every other reason — ``length``, ``content_filter``, a native malformed
# marker, or anything unrecognized — fails closed (#230 / C117).
# Only an explicit ``stop`` completes a turn. A missing terminal reason
# (``None``) means the stream closed without the provider signalling
# completion — a clean-EOF truncation — and must fail closed like any other
# non-success reason (#230).
_CLEAN_FINISH_REASONS = frozenset({"stop"})


class UnmappedModelError(ValueError):
    """A model whose required output-token limit can't be derived from metadata.

    Subclasses ``ValueError`` so the pre-#250 ``pytest.raises(ValueError, ...)``
    contract on ``_build_litellm_kwargs`` still holds, while giving the streaming
    loop a distinct type to catch and fail closed on (#250) — a clear one-time
    surfaced error, never a per-turn uncaught crash and never a guessed cap.
    """


def _required_output_limit(model: str) -> int | None:
    try:
        _, provider, _, _ = litellm.get_llm_provider(model)
    except Exception as exc:
        raise UnmappedModelError(
            f"Unable to resolve provider metadata for model '{model}'"
        ) from exc

    if provider != "anthropic":
        return None

    try:
        limit = litellm.get_max_tokens(model)
    except Exception as exc:
        raise UnmappedModelError(
            f"Provider '{provider}' requires an explicit output-token limit, but "
            f"model '{model}' has no output-token metadata"
        ) from exc

    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise UnmappedModelError(
            f"Provider '{provider}' requires an explicit output-token limit, but "
            f"model '{model}' has no output-token metadata"
        )
    return limit


from app.lib.agent.prompt_composition import (
    compose_system_prompt,
    compose_system_prompt_parts,
)
from app.lib.agent.context_telemetry import (
    _compute_composition,
    _estimate_payload_tokens,
)


def resolve_model(conversation) -> str:
    """Silent fallback chain: ``conversation.model → agent.model → DEFAULT_MODEL``.

    Any value not in ``get_model_ids()`` is treated as missing — no error event, no
    SSE banner. The user picked simplicity per the Phase 4 plan.
    """
    from app.lib.files import agents as files_agents
    from app.lib.files.base import SlugError

    candidate = getattr(conversation, "model", None) if conversation else None
    candidate = _resolve_legacy_model(candidate)
    if candidate and candidate in _known_model_ids():
        return candidate

    agent_slug = getattr(conversation, "agent_slug", None) if conversation else None
    if agent_slug:
        try:
            agent = files_agents.get_agent(agent_slug)
        except SlugError:
            agent = None
        agent_model = _resolve_legacy_model(agent.model if agent else None)
        if agent_model and agent_model in _known_model_ids():
            return agent_model

    return settings.DEFAULT_MODEL


def _known_model_ids() -> set[str]:
    return get_model_ids() | LEGACY_BUILTINS.keys()


def _config_key_value(config_key: str) -> str | None:
    """env (upper-cased key) -> config.json, per the config resolution convention."""
    from app.lib.config_manager import config_manager

    return os.getenv(config_key.upper()) or config_manager.get(config_key) or None


def _resolve_legacy_model(model_id: str | None) -> str | None:
    """Map a pre-OpenRouter built-in id: keep it when its direct provider key is
    configured, else its OpenRouter equivalent (or settings.DEFAULT_MODEL if it has none).
    Non-legacy ids pass through unchanged."""
    if model_id not in LEGACY_BUILTINS:
        return model_id
    mapped, direct_key = LEGACY_BUILTINS[model_id]
    if _config_key_value(direct_key):
        return model_id
    return mapped or settings.DEFAULT_MODEL


def _get_api_key_for_model(model_id: str) -> str | None:
    """Get the API key for the given model from env/config."""
    for entry in get_model_registry():
        if entry["id"] == model_id:
            return _config_key_value(entry["config_key"])
    if model_id in LEGACY_BUILTINS:
        return _config_key_value(LEGACY_BUILTINS[model_id][1])
    return None


def _get_base_url_for_model(model_id: str) -> str | None:
    for entry in get_model_registry():
        if entry["id"] == model_id:
            return entry.get("base_url") or None
    return None


def _api_base_kwargs(model_id: str) -> dict:
    base_url = _get_base_url_for_model(model_id)
    return {"api_base": base_url} if base_url else {}


# ponytail: matches the "<X> API key not configured" wording every key-gated
# tool uses today; give ToolResult a typed error_class if a tool words it otherwise.
_MISSING_KEY_RE = re.compile(r"api[_ ]key.{0,40}not configured", re.IGNORECASE)


def _missing_config_notice(tool_name: str, result: str | None) -> dict | None:
    """A user-visible notice when a tool failed for missing config (#312).

    The error alone only reaches the model; C187's web_search failures were
    never shown to the user.
    """
    try:
        data = json.loads(result) if result else None
    except (TypeError, ValueError):
        return None
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, str) or not _MISSING_KEY_RE.search(error):
        return None
    return {
        "type": "notice",
        "kind": "missing_config",
        "tool": tool_name,
        "message": error,
    }


class InvestmentAgent:
    """Manages agent lifecycle for a user session."""

    def __init__(
        self,
        user_id: int,
        db: Session,
        conversation_id: int | None = None,
        model: str | None = None,
        config: HarnessConfig | None = None,
        trigger: MutationTrigger | None = None,
    ):
        self.user_id = user_id
        self.db = db
        self.conversation_id = conversation_id
        self.config = config or DEFAULT_HARNESS_CONFIG

        # Load user permission config from ~/.nirvana/config.json
        if not self.config.permissions_config:
            try:
                from app.lib.config_manager import config_manager

                user_config = config_manager.get_all()
                if user_config.get("permissions"):
                    from dataclasses import replace

                    self.config = replace(self.config, permissions_config=user_config)
            except Exception as perm_err:
                logger.warning(
                    "Failed to load permissions from config; falling back to defaults: %s",
                    perm_err,
                )

        self.skill_manager = None
        self.registry = build_builtin_registry()
        self.tool_context = ToolContext(
            db=db,
            user_id=user_id,
            conversation_id=conversation_id,
            skill_manager=self.skill_manager,
            trigger=trigger,
            permissions_config=self.config.permissions_config,
        )

        # Resolve the conversation row once per turn (each chat request builds
        # a fresh InvestmentAgent; see services/chat_service.py).
        conversation = self._load_conversation()

        # Dynamic skill & MCP scoping: if a skill was deleted (or none are
        # enabled for this agent-bound thread), prune the `skill` tool so the
        # model never sees or invokes a dead skill harness.
        self._mcp_server_slugs: list[str] | None = None
        active_skill_slugs: frozenset[str] | None = None
        try:
            from app.lib.files import agents as files_agents
            from app.lib.files import skills as files_skills
            from app.lib.files.base import SlugError

            conv_agent_slug = getattr(conversation, "agent_slug", None) if conversation else None
            bound_agent = None
            if conv_agent_slug:
                try:
                    bound_agent = files_agents.get_agent(conv_agent_slug)
                except SlugError:
                    bound_agent = None

            if bound_agent is not None:
                conv_skills = list(getattr(conversation, "skill_slugs", None) or [])
                valid_skills: set[str] = set()
                for s_slug in conv_skills:
                    try:
                        if files_skills.get_skill(s_slug) is not None:
                            valid_skills.add(s_slug)
                    except SlugError:
                        continue
                active_skill_slugs = frozenset(valid_skills)
            else:
                on_disk_skills = {s.slug for s in files_skills.list_skills()}
                if not on_disk_skills:
                    active_skill_slugs = frozenset()

            if conversation is not None:
                raw_mcp = getattr(conversation, "mcp_server_slugs", None)
                if isinstance(raw_mcp, list):
                    self._mcp_server_slugs = list(raw_mcp)
        except Exception:
            pass

        self.tool_context.allowed_skill_slugs = active_skill_slugs

        # Model: explicit override (e.g. user picked a chip) wins, otherwise
        # silent fallback through conversation.model → agent.model → DEFAULT.
        if model and model in get_model_ids():
            self.model = model
        else:
            self.model = resolve_model(conversation)
        self.tool_context.model = self.model

        # Build layered system prompt from the current on-disk composition.
        memory_facts = self._get_memory_facts()
        denied_tools = set(
            ((self.config.permissions_config or {}).get("permissions") or {}).get(
                "deny", []
            )
            or []
        )
        if active_skill_slugs is not None and len(active_skill_slugs) == 0:
            self.registry.unregister("skill")
            denied_tools.add("skill")
        self.system_prompt_parts = compose_system_prompt_parts(
            conversation=conversation,
            memory_facts=memory_facts,
            denied_tools=denied_tools or None,
        )
        self.system_prompt = "\n\n".join(
            text for _name, text in self.system_prompt_parts
        )

    def _load_conversation(self):
        """Read the conversation row for this turn, or None if not attached."""
        if not self.conversation_id:
            return None
        from app.models.conversation import Conversation

        return (
            self.db.query(Conversation)
            .filter(Conversation.id == self.conversation_id)
            .first()
        )

    def _log_extra(self, iteration: int | None = None) -> dict:
        """Structured logging context attached to every harness log record."""
        extra = {
            "user_id": self.user_id,
            "conversation_id": self.conversation_id,
        }
        if iteration is not None:
            extra["iteration"] = iteration
        return extra

    @staticmethod
    def _log_interrupted_call(
        turn_log, iteration, llm_start, finish_reason, usage, response_text
    ) -> None:
        """Record a billable LLM call that was cut short (cancel/error) (#230).

        Without this an interrupted call never reaches ``log_llm_call`` and
        vanishes from telemetry. Unknown usage stays ``None`` (not 0) so the
        cost of a partial call isn't silently reported as free.
        """
        turn_log.log_llm_call(
            iteration=iteration,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            cost_usd=None,
            duration_ms=int((time.monotonic() - llm_start) * 1000),
            finish_reason=finish_reason,
            response_text=response_text or None,
            status="interrupted",
        )

    def _model_context_window(self) -> int:
        model = getattr(self, "model", None)
        if not model:
            return 200_000
        for entry in get_model_registry():
            if entry.get("id") == model:
                cw = entry.get("context_window")
                if isinstance(cw, int) and cw > 0:
                    return cw
        candidates = [model]
        if model.startswith("openrouter/"):
            stripped = model.removeprefix("openrouter/")
            candidates.append(stripped)
            if "/" in stripped:
                candidates.append(stripped.split("/", 1)[1])
        for cand in candidates:
            try:
                info = litellm.get_model_info(cand)
                cw = info.get("max_input_tokens") or info.get("max_tokens")
                if isinstance(cw, int) and cw > 0:
                    return cw
            except Exception:
                continue
        return 200_000

    async def _assemble_tool_pool(self) -> None:
        """Assemble and freeze the tool registry (IP5 invariant).

        Called once per stream_response invocation. Built-in tools are joined by
        the enabled MCP servers' tools (Phase 3a, #99), then progressive tool
        disclosure (#134) replaces large MCP catalogs behind search/describe/call
        bridges if they exceed 10% of the model context window, before freeze.
        """
        if self.registry.is_frozen:
            return
        try:
            scoped_mcp = getattr(self, "_mcp_server_slugs", None)
            if scoped_mcp is not None:
                from app.lib.files import mcp_servers as mcp_files

                allowed_set = set(scoped_mcp)
                servers = [
                    s
                    for s in mcp_files.list_servers(enabled_only=True)
                    if s.slug in allowed_set
                ]
                mcp_tools = await assemble_mcp_tools(servers=servers)
            else:
                mcp_tools = await assemble_mcp_tools()
            self.registry.merge(mcp_tools)
        except Exception:  # noqa: BLE001 — MCP must never break turn assembly
            logger.warning(
                "MCP tool assembly failed; continuing with built-ins", exc_info=True
            )
        from app.lib.agent.tool_disclosure import apply_progressive_disclosure

        self._visible_tool_schemas = apply_progressive_disclosure(
            self.registry, context_window=self._model_context_window()
        )
        self.registry.freeze()

    def _get_memory_facts(self) -> list[dict]:
        """Get user's memory facts for system prompt injection."""
        user = self.db.query(User).filter(User.id == self.user_id).first()
        if not user or not user.ai_memory_enabled:
            return []

        facts = (
            self.db.query(MemoryFact)
            .filter(MemoryFact.user_id == self.user_id)
            .order_by(MemoryFact.id.asc())
            .limit(100)
            .all()
        )
        return [{"type": f.fact_type, "content": f.content} for f in facts]

    @staticmethod
    def _supports_anthropic_cache_control(model: str) -> bool:
        lower = (model or "").lower()
        return "anthropic/" in lower or lower.startswith("claude-")

    def _build_litellm_kwargs(self, messages: list[dict], tools: list[dict]) -> dict:
        """Build kwargs for litellm.acompletion call."""
        cache_anthropic = self._supports_anthropic_cache_control(self.model)
        openai_messages = convert_messages_to_openai(
            messages,
            self.system_prompt,
            system_parts=getattr(self, "system_prompt_parts", None),
            cache_anthropic=cache_anthropic,
        )
        openai_tools = (
            anthropic_tools_to_openai(tools, cache_anthropic=cache_anthropic)
            if tools
            else []
        )
        api_key = _get_api_key_for_model(self.model)
        kwargs: dict = {
            "model": self.model,
            "messages": openai_messages,
            "stream": True,
            "timeout": settings.LLM_OVERALL_TIMEOUT_SECONDS,
            "num_retries": 0,
            # Opt into the final usage chunk; without this LiteLLM streams no
            # token counts and cost can't be derived. The usage chunk has an
            # empty ``choices`` array (handled in the stream loop below).
            "stream_options": {"include_usage": True},
        }
        output_limit = _required_output_limit(self.model)
        if output_limit is not None:
            kwargs["max_tokens"] = output_limit
        if api_key:
            kwargs["api_key"] = api_key
        base_url = _get_base_url_for_model(self.model)
        if base_url:
            kwargs["api_base"] = base_url
            if not api_key:
                kwargs["api_key"] = "local"  # LiteLLM requires a non-empty key
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"
        return kwargs

    async def stream_response(
        self,
        messages: list[dict],
        resume_context: dict | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream a turn; see ``_stream_response`` for the event contract.

        Closes the turn log on any cancellation. The LLM phase logs its own
        cancel; a cancel while a tool runs (e.g. a long delegate_task) used to
        leave the turn with no ``turn_end`` at all (#321, C188).
        """
        self._turn_log = None
        self._in_flight_tools: list[str] = []
        inner = self._stream_response(messages, resume_context=resume_context)
        try:
            async with aclosing(inner):
                async for event in inner:
                    yield event
        except (asyncio.CancelledError, GeneratorExit):
            turn_log = self._turn_log
            if turn_log is not None and not turn_log.ended:
                extra: dict = {"phase": "tools"}
                if self._in_flight_tools:
                    extra["in_flight"] = list(self._in_flight_tools)
                turn_log.log_context_event("cancelled", **extra)
                turn_log.log_turn_end()
            raise
        except Exception as exc:
            turn_log = self._turn_log
            if turn_log is not None and not turn_log.ended:
                turn_log.log_context_event(
                    "error", error_type=type(exc).__name__
                )
                turn_log.log_turn_end()
            raise
        finally:
            self._in_flight_tools = []

    async def _drain_tool_events(self, coro, holder: dict):
        """Run ``coro`` while yielding events tools push via ``ToolContext.emit``.

        The coroutine's return value lands in ``holder["result"]``. The emit
        channel is closed (set back to None) when the batch ends or is cancelled.
        """
        queue: asyncio.Queue = asyncio.Queue()
        self.tool_context.emit = queue.put_nowait
        task = asyncio.ensure_future(coro)
        getter = None
        try:
            while True:
                getter = asyncio.ensure_future(queue.get())
                done, _ = await asyncio.wait(
                    {task, getter}, return_when=asyncio.FIRST_COMPLETED
                )
                if getter in done:
                    yield getter.result()
                    continue
                getter.cancel()
                break
            while not queue.empty():
                yield queue.get_nowait()
            holder["result"] = task.result()
        finally:
            self.tool_context.emit = None
            if getter is not None and not getter.done():
                getter.cancel()
            if not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass

    async def _stream_response(
        self,
        messages: list[dict],
        resume_context: dict | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream agent response with tool use support.

        ``resume_context`` (optional) re-enters the loop after a user-confirmed
        pending action executed out-of-band. It carries the executed tool's
        ``tool_name``, ``tool_input`` and ``result`` (str). The result is
        seeded into the scratchpad so the resumed turn sees it as if the agent
        had just run the tool, and the first iteration prompt instructs the
        agent to continue from the confirmation. Keeps the agent from dead-
        ending after an ``Ask`` permission (GH #19).

        Yields event dicts:
        - {"type": "token", "content": "..."}
        - {"type": "thinking", "content": "..."}  (model reasoning deltas)
        - {"type": "tool_call_start", "tool": "...", "tool_use_id": "..."}
        - {"type": "tool_call_progress", "tool_use_id": "...", "chars": N, "lines": N}
        - {"type": "tool_call", "tool": "...", "input": {...}}
        - {"type": "tool_result", "tool": "...", "output": {...}}
        - {"type": "action_proposed", "action_id": ..., "description": "..."}
        - {"type": "notice", "kind": "missing_config", "tool": "...", "message": "..."}
        - {"type": "subagent_step", "child": N, "goal": "...", "status": "started|thinking|tool|done|timed_out|failed", "tool": "...", "ok": bool}
        - {"type": "tool_limit", "tool": "...", "warning": "...", "blocked": false}
        - {"type": "context_cleared", "cleared_count": N, "kept_count": N}
        - {"type": "done", "content": "...", "usage": {...}}
        - {"type": "error", "message": "..."}
        """
        # Assemble external tools then freeze the pool for the session (IP5).
        await self._assemble_tool_pool()
        all_tool_schemas = getattr(
            self, "_visible_tool_schemas", None
        ) or self.registry.to_api_schemas()

        from app.lib.agent.hooks import run_hooks

        await run_hooks(
            "session_start",
            {
                "conversation_id": self.conversation_id,
                "user_id": self.user_id,
                "model": self.model,
            },
        )

        # Extract query from last user message
        last_message = messages[-1]
        raw_content = last_message.get("content", "")
        if isinstance(raw_content, list):
            query_text = " ".join(
                block.get("text", "")
                for block in raw_content
                if isinstance(block, dict) and block.get("type") == "text"
            )
        else:
            query_text = str(raw_content)

        scratchpad = Scratchpad(
            query_text,
            conversation_id=self.conversation_id,
            turn_scoped=(resume_context is None),
        )

        # Resume-after-confirmation: prime the scratchpad with the executed
        # tool result so the agent can continue its plan instead of stalling.
        resume_prompt = None
        if resume_context:
            r_tool = resume_context.get("tool_name", "action")
            r_input = resume_context.get("tool_input", {}) or {}
            r_result = resume_context.get("result", "")
            scratchpad.record_tool_call(r_tool)
            scratchpad.add_tool_result(r_tool, r_input, str(r_result))
            resume_prompt = build_iteration_prompt(
                query_text,
                scratchpad.get_tool_results(),
                scratchpad.format_tool_usage_for_prompt(),
            )

        # Turn logger — structured JSONL to ~/.nirvana/logs/
        turn_log = TurnLogger(self.conversation_id)
        self._turn_log = turn_log
        conversation = self._load_conversation()
        agent_slug = getattr(conversation, "agent_slug", None) if conversation else None
        turn_log.log_turn_start(
            query=query_text,
            model=self.model,
            agent_slug=agent_slug,
            system_prompt=self.system_prompt,
        )

        # Prior conversation turns are static context; we rebuild the last user turn each iteration
        context_messages = list(messages[:-1])

        # Inject ephemeral verifier feedback from the previous failed turn (#279).
        # Stored in session_memory by the prior stream_response; cleared here after
        # reading so it fires exactly once and is never persisted as a Message.
        if conversation is not None:
            _sm = conversation.session_memory or {}
            _vf = _sm.get("verifier_feedback") if isinstance(_sm, dict) else None
            if _vf:
                context_messages.append({"role": "user", "content": _vf})
                try:
                    _sm_copy = dict(_sm)
                    _sm_copy.pop("verifier_feedback", None)
                    conversation.session_memory = _sm_copy
                    self.db.commit()
                except Exception:
                    try:
                        self.db.rollback()
                    except Exception:
                        pass
        # iteration 1: raw query, or the resume prompt when continuing after a
        # confirmed action (already carries the executed tool result).
        current_prompt = resume_prompt if resume_prompt else query_text
        overflow_retries = 0
        verifier_repair_attempts = 0
        iteration = 0
        breakers = BreakerBox(
            max_consecutive=self.config.tool_breaker_max_consecutive,
            max_total=self.config.tool_breaker_max_total,
        )
        tool_breaker = breakers.get("tool")
        llm_breaker = breakers.get("llm")

        # Cumulative turn usage across every LLM call in this user-visible turn
        # (#234). Distinct from TurnLogger's per-call accumulators, which feed
        # the JSONL ``turn_end`` summary / Log Inspector (audit telemetry, every
        # completed call). These feed the terminal ``done`` event and the
        # assistant-message metadata persisted from it — the user-facing "what
        # did this turn cost" surface. Both sum per call, but this path keeps an
        # explicit ``complete`` flag instead of folding unknown telemetry into 0
        # (turn_logger.py:134-136 coerces unknown to 0 for log aggregation; the
        # message-metadata path must not — unknown stays unknown). The two
        # accumulators are independent: ``done.usage`` never flows back into the
        # turn log, so the Log Inspector never double-counts.
        cumulative_input_tokens = 0
        cumulative_output_tokens = 0
        cumulative_cost = 0.0
        usage_complete = True  # False if any call lacked token telemetry
        cost_complete = True  # False if any call lacked a computable cost

        # tool_use_id → raw envelope, accumulated across the turn's tool calls.
        # The end-of-turn verifier reconciles the answer's figures against it (#277).
        session_tool_calls: dict = {}

        while iteration < self.config.max_iterations:
            iteration += 1
            full_response_text = ""

            api_messages = context_messages + [
                {"role": "user", "content": current_prompt}
            ]
            try:
                kwargs = self._build_litellm_kwargs(api_messages, all_tool_schemas)
            except UnmappedModelError as exc:
                # An unmapped model can't yield the provider-required output-token
                # limit derived in #235. Fail closed with one clear surfaced error
                # instead of letting the ValueError crash the generator every turn
                # (#250) — and never guess a numeric cap.
                logger.warning(
                    "Unmapped model %s — failing closed: %s",
                    self.model,
                    exc,
                    extra=self._log_extra(iteration),
                )
                turn_log.log_context_event(
                    "unmapped_model", iteration=iteration, model=self.model
                )
                turn_log.log_turn_end()
                yield {"type": "error", "message": str(exc)}
                return

            restart_iteration = False
            llm_attempt = 0
            while True:
                llm_attempt += 1
                llm_start = time.monotonic()
                finish_reason = None
                usage = None
                data_started = False
                pending_tool_calls: dict[int, dict] = {}
                last_chunk = None
                usage_chunk = None
                response_stream = None

                try:
                    response_stream = stream_chunks_with_timeouts(
                        litellm.acompletion, kwargs
                    )
                    async for chunk in response_stream:
                        last_chunk = chunk
                        if getattr(chunk, "usage", None):
                            usage = chunk.usage
                            usage_chunk = chunk
                        if not chunk.choices:
                            continue
                        choice = chunk.choices[0]
                        delta = choice.delta
                        finish_reason = choice.finish_reason or finish_reason

                        # Reasoning models think before answering; surface it so
                        # a long think is never a blank screen (#310, C186).
                        reasoning = getattr(delta, "reasoning_content", None)
                        if isinstance(reasoning, str) and reasoning:
                            data_started = True
                            yield {"type": "thinking", "content": reasoning}

                        if delta.content:
                            data_started = True
                            full_response_text += delta.content
                            yield {"type": "token", "content": delta.content}

                        if delta.tool_calls:
                            data_started = True
                            for tc in delta.tool_calls:
                                idx = tc.index
                                if idx not in pending_tool_calls:
                                    pending_tool_calls[idx] = {
                                        "id": "",
                                        "name": "",
                                        "arguments": "",
                                    }
                                if tc.id:
                                    pending_tool_calls[idx]["id"] = tc.id
                                if tc.function:
                                    pc_live = pending_tool_calls[idx]
                                    if tc.function.name:
                                        pc_live["name"] = tc.function.name
                                        if not pc_live.get("announced"):
                                            pc_live["announced"] = True
                                            yield {
                                                "type": "tool_call_start",
                                                "tool": pc_live["name"],
                                                "tool_use_id": pc_live["id"],
                                            }
                                    if tc.function.arguments:
                                        pc_live["arguments"] += tc.function.arguments
                                        # Large args (code) stream for a minute;
                                        # report size every ~1KB so the UI can show
                                        # "Writing… N lines" (#310, C187).
                                        n = len(pc_live["arguments"])
                                        if n - pc_live.get("reported", 0) >= 1024:
                                            pc_live["reported"] = n
                                            yield {
                                                "type": "tool_call_progress",
                                                "tool": pc_live["name"],
                                                "tool_use_id": pc_live["id"],
                                                "chars": n,
                                                "lines": pc_live["arguments"].count(
                                                    "\\n"
                                                )
                                                + 1,
                                            }

                    response_cost = None
                    cost_chunk = usage_chunk if usage_chunk is not None else last_chunk
                    if cost_chunk is not None:
                        hidden = getattr(cost_chunk, "_hidden_params", None)
                        if hidden:
                            response_cost = hidden.get("response_cost")
                    # OpenRouter reports actual billed USD on usage.cost while
                    # LiteLLM leaves streaming _hidden_params["response_cost"] = None.
                    if response_cost is None and usage is not None:
                        raw_usage_cost = getattr(usage, "cost", None)
                        if isinstance(raw_usage_cost, (int, float)) and not isinstance(
                            raw_usage_cost, bool
                        ):
                            response_cost = float(raw_usage_cost)
                    if response_cost is None and usage is not None:
                        try:
                            prompt_cost, completion_cost = cost_per_token(
                                model=self.model,
                                prompt_tokens=usage.prompt_tokens or 0,
                                completion_tokens=usage.completion_tokens or 0,
                            )
                            response_cost = (prompt_cost or 0.0) + (
                                completion_cost or 0.0
                            )
                        except Exception as cost_err:
                            logger.debug("cost_per_token failed: %s", cost_err)

                    llm_duration_ms = int((time.monotonic() - llm_start) * 1000)
                    # #257: compute per-call composition from the exact kwargs sent.
                    # system message is always first; prior turns follow; current
                    # prompt is last. tools are the frozen schema list.
                    _sent_messages = kwargs["messages"]
                    _composition = _compute_composition(
                        model=self.model,
                        system_message=_sent_messages[0],
                        prior_messages=_sent_messages[1:-1],
                        current_message=_sent_messages[-1],
                        tools=kwargs.get("tools") or [],
                    )
                    turn_log.log_llm_call(
                        iteration=iteration,
                        input_tokens=usage.prompt_tokens if usage else None,
                        output_tokens=usage.completion_tokens if usage else None,
                        cost_usd=response_cost,
                        duration_ms=llm_duration_ms,
                        finish_reason=finish_reason,
                        response_text=full_response_text or None,
                        composition=_composition,
                        usage=usage,
                    )
                    # Fold this call's telemetry into the turn cumulative (#234).
                    # Unknown usage/cost is flagged, never silently counted as
                    # measured-zero: a call without a usage chunk leaves the token
                    # totals as a flagged partial sum and forces ``cost_usd`` to
                    # None on the terminal event (a partial bill would mislead).
                    if usage is not None:
                        cumulative_input_tokens += usage.prompt_tokens or 0
                        cumulative_output_tokens += usage.completion_tokens or 0
                    else:
                        usage_complete = False
                    # Only fold in real numbers — a non-numeric response_cost (e.g.
                    # a mocked chunk without _hidden_params) is treated as unknown,
                    # matching TurnLogger's _as_number_or_none defense
                    # (turn_logger.py:285-303) so the cumulative never carries junk.
                    if isinstance(response_cost, (int, float)) and not isinstance(
                        response_cost, bool
                    ):
                        cumulative_cost += response_cost
                    else:
                        cost_complete = False

                    llm_breaker.record_success()
                    log_attempt(
                        logger,
                        attempt=llm_attempt,
                        failure_class=None,
                        backoff_seconds=None,
                        data_started=data_started,
                        outcome="success",
                        turn_log=turn_log,
                    )
                    break

                except asyncio.CancelledError:
                    log_attempt(
                        logger,
                        attempt=llm_attempt,
                        failure_class=FailureClass.CANCELLATION,
                        backoff_seconds=None,
                        data_started=data_started,
                        outcome="cancelled",
                        turn_log=turn_log,
                    )
                    aclose = getattr(response_stream, "aclose", None)
                    if aclose is not None:
                        try:
                            await aclose()
                        except Exception:
                            pass
                    self._log_interrupted_call(
                        turn_log,
                        iteration,
                        llm_start,
                        finish_reason,
                        usage,
                        full_response_text,
                    )
                    turn_log.log_context_event("cancelled", iteration=iteration)
                    turn_log.log_turn_end()
                    raise
                except litellm.ContextWindowExceededError as error:
                    failure_class = FailureClass.CONTEXT_OVERFLOW
                    llm_breaker.record_failure()
                    self._log_interrupted_call(
                        turn_log,
                        iteration,
                        llm_start,
                        finish_reason,
                        usage,
                        full_response_text,
                    )
                    if data_started:
                        log_attempt(
                            logger,
                            attempt=llm_attempt,
                            failure_class=failure_class,
                            backoff_seconds=None,
                            data_started=True,
                            outcome="incomplete",
                            turn_log=turn_log,
                            error=error,
                        )
                        turn_log.log_turn_end()
                        message, action = user_message(failure_class, error, self.model)
                        yield {
                            "type": "incomplete",
                            "reason": failure_class.value,
                            "message": message,
                            "action": action,
                            "content": full_response_text or None,
                        }
                        return
                    if (
                        overflow_retries < self.config.max_overflow_retries
                        and not llm_breaker.should_stop()
                    ):
                        overflow_retries += 1
                        log_attempt(
                            logger,
                            attempt=llm_attempt,
                            failure_class=failure_class,
                            backoff_seconds=0.0,
                            data_started=False,
                            outcome="retrying",
                            turn_log=turn_log,
                            error=error,
                        )
                        turn_log.log_context_event(
                            "overflow_retry",
                            iteration=iteration,
                            retry=overflow_retries,
                        )
                        # Escalate across retries: retry 1 keeps overflow_keep_tool_uses;
                        # retry 2+ clears all tool results and trims oldest prior history.
                        keep_n = (
                            self.config.overflow_keep_tool_uses
                            if overflow_retries == 1
                            else 0
                        )
                        cleared = scratchpad.clear_oldest_tool_results(keep_n)
                        if (overflow_retries >= 2 or cleared == 0) and context_messages:
                            drop = max(1, len(context_messages) // 2)
                            context_messages = context_messages[drop:]
                            while (
                                context_messages
                                and context_messages[0].get("role") != "user"
                            ):
                                context_messages.pop(0)
                        tool_text = scratchpad.get_tool_results()
                        if tool_text:
                            current_prompt = build_iteration_prompt(
                                query_text,
                                tool_text,
                                scratchpad.format_tool_usage_for_prompt(),
                            )
                        restart_iteration = True
                        break
                    log_attempt(
                        logger,
                        attempt=llm_attempt,
                        failure_class=failure_class,
                        backoff_seconds=None,
                        data_started=False,
                        outcome=(
                            "circuit-open" if llm_breaker.should_stop() else "exhausted"
                        ),
                        turn_log=turn_log,
                        error=error,
                    )
                    turn_log.log_context_event(
                        "overflow_exhausted", iteration=iteration
                    )
                    turn_log.log_turn_end()
                    message, action = user_message(failure_class, error, self.model)
                    yield {
                        "type": "error",
                        "message": message,
                        "kind": failure_class.value,
                        "action": action,
                    }
                    return
                except Exception as error:
                    failure_class = classify_failure(error)
                    llm_breaker.record_failure()
                    self._log_interrupted_call(
                        turn_log,
                        iteration,
                        llm_start,
                        finish_reason,
                        usage,
                        full_response_text,
                    )
                    if data_started:
                        log_attempt(
                            logger,
                            attempt=llm_attempt,
                            failure_class=failure_class,
                            backoff_seconds=None,
                            data_started=True,
                            outcome="incomplete",
                            turn_log=turn_log,
                            error=error,
                        )
                        turn_log.log_turn_end()
                        message, action = user_message(failure_class, error, self.model)
                        yield {
                            "type": "incomplete",
                            "reason": failure_class.value,
                            "message": message,
                            "action": action,
                            "content": full_response_text or None,
                        }
                        return
                    can_retry = (
                        should_retry(failure_class, data_started=False)
                        and llm_attempt <= settings.LLM_RETRY_COUNT
                        and not llm_breaker.should_stop()
                    )
                    if can_retry:
                        await wait_before_retry(
                            error,
                            attempt=llm_attempt,
                            failure_class=failure_class,
                            logger=logger,
                            turn_log=turn_log,
                        )
                        continue
                    log_attempt(
                        logger,
                        attempt=llm_attempt,
                        failure_class=failure_class,
                        backoff_seconds=None,
                        data_started=False,
                        outcome=(
                            "circuit-open" if llm_breaker.should_stop() else "failed"
                        ),
                        turn_log=turn_log,
                        error=error,
                    )
                    turn_log.log_turn_end()
                    message, action = user_message(failure_class, error, self.model)
                    yield {
                        "type": "error",
                        "message": message,
                        "kind": failure_class.value,
                        "action": action,
                    }
                    return

            if restart_iteration:
                continue

            # No tool calls → either a real answer or a starved completion.
            if not pending_tool_calls:
                # Fail closed on any non-clean terminal finish reason (#230 /
                # C117). Only a clean completion may be emitted as ``done`` and
                # persisted as complete (see ``_CLEAN_FINISH_REASONS``). Every
                # other reason means the text is not a trustworthy answer:
                # ``length`` (output cap hit mid-answer), ``content_filter`` (the
                # provider blocked the text), a native malformed marker, a
                # missing terminal reason (clean-EOF truncation), or a value the
                # harness does not recognize. Surface a typed ``incomplete``
                # event carrying the raw reason and end the turn.
                if finish_reason not in _CLEAN_FINISH_REASONS:
                    logger.warning(
                        "Non-clean finish_reason=%s — failing closed",
                        finish_reason,
                        extra=self._log_extra(iteration),
                    )
                    turn_log.log_turn_end()
                    yield {
                        "type": "incomplete",
                        "reason": finish_reason,
                        "content": full_response_text or None,
                    }
                    return
                # An empty completion even with a clean finish_reason (no text,
                # no tool calls, nothing raised) is not a successful turn —
                # surface it as a failed turn instead of a silent empty "done".
                if not full_response_text.strip():
                    logger.warning(
                        "Empty completion (no content, no tool calls) — treating "
                        "as a failed turn",
                        extra=self._log_extra(iteration),
                    )
                    turn_log.log_turn_end()
                    yield {
                        "type": "error",
                        "message": (
                            "The model returned an empty response. The provider "
                            "may be rate-limited or out of API credits — check "
                            "your plan and try again."
                        ),
                    }
                    return
                # Post-turn verification (#277/#279): reconcile the answer's
                # numeric figures against this session's tool-call envelopes
                # (including stored handles produced by delegated subagents).
                # When verification fails and the in-turn repair budget permits,
                # run 1 automatic self-correction pass before emitting ``done``;
                # if still unresolved, yield ``done`` followed by a discrete
                # ``verifier_disclosure`` event and persist next-turn feedback.
                verify_calls = dict(session_tool_calls)
                if self.conversation_id is not None:
                    for handle, _path in result_store.list_handles(
                        self.conversation_id
                    ):
                        key = f"handle:{handle}"
                        if key in verify_calls:
                            continue
                        rec = result_store.load(self.conversation_id, handle)
                        if isinstance(rec, dict) and "result" in rec:
                            verify_calls[key] = rec["result"]

                vr = None
                if full_response_text:
                    artifact = _extract_numeric_artifact(
                        full_response_text,
                        session_tool_calls=verify_calls,
                    )
                    if artifact.claims:
                        vr = verify_analysis(
                            artifact,
                            session_tool_calls=verify_calls,
                            turn_logger=turn_log,
                        )

                if (
                    vr is not None
                    and not vr.passed
                    and verifier_repair_attempts < self.config.max_verifier_repairs
                    and iteration < self.config.max_iterations
                ):
                    verifier_repair_attempts += 1
                    failed_checks = sorted({f.check for f in vr.failures})
                    shown_failures = vr.failures[:10]
                    detail = "; ".join(f.detail for f in shown_failures)
                    if len(vr.failures) > len(shown_failures):
                        detail += f" (+{len(vr.failures) - len(shown_failures)} more)"
                    turn_log.log_context_event(
                        "verifier_retry",
                        iteration=iteration,
                        checks_failed=failed_checks,
                    )
                    yield {
                        "type": "verifier_retry",
                        "checks_failed": failed_checks,
                        "message": "Verifying figures and recomputing…",
                    }
                    repair_note = (
                        "[VERIFIER — IN-TURN REPAIR REQUIRED]\n"
                        "Your draft answer did not pass numeric verification and was "
                        "not shown to the user.\n"
                        f"Failed checks: {', '.join(failed_checks)}.\n"
                        f"Issues: {detail}.\n"
                        "Resolve this now: call the needed market/macro/filings tool "
                        "or compute the figure in execute_python so every number is "
                        "grounded in a tool result from this session, or remove/qualify "
                        "any figure you cannot verify, then write your final answer."
                    )
                    base_prompt = build_iteration_prompt(
                        query_text,
                        scratchpad.get_tool_results(),
                        scratchpad.format_tool_usage_for_prompt(),
                    )
                    current_prompt = f"{base_prompt}\n\n{repair_note}"
                    continue

                yield {
                    "type": "done",
                    "content": full_response_text,
                    "usage": {
                        "input_tokens": cumulative_input_tokens,
                        "output_tokens": cumulative_output_tokens,
                        # A partial bill is misleading: if any call's cost was
                        # unknown, report cost as unknown rather than a silent
                        # under-count (#234).
                        "cost_usd": cumulative_cost if cost_complete else None,
                        # True only when every call in the turn carried token
                        # telemetry AND a computable cost. The flag is the
                        # "unknown stays unknown" signal — callers must check it
                        # before trusting the (possibly partial) token sums.
                        "complete": usage_complete and cost_complete,
                    },
                }

                if vr is not None and not vr.passed:
                    summary = build_verification_summary(artifact, vr, verify_calls)
                    yield {
                        "type": "verifier_disclosure",
                        "checks_failed": summary["checks_failed"],
                        "disclosure": vr.disclosure,
                        "repaired": vr.repaired,
                        "total_claims": summary["total_claims"],
                        "verified_count": summary["verified_count"],
                        "unverified_count": summary["unverified_count"],
                        "stale_count": summary["stale_count"],
                        "unverified": summary["unverified"],
                        "stale": summary["stale"],
                    }
                    # Persist feedback for next-turn injection (#279). Ephemeral:
                    # read and cleared at the start of the following stream_response.
                    if self.conversation_id and self.db:
                        try:
                            from app.models.conversation import Conversation

                            conv = (
                                self.db.query(Conversation)
                                .filter(Conversation.id == self.conversation_id)
                                .first()
                            )
                            if conv is not None:
                                existing = dict(conv.session_memory or {})
                                checks = ", ".join(summary["checks_failed"])
                                shown_unverified = [
                                    u["raw"] for u in summary["unverified"][:10]
                                ]
                                extra = len(summary["unverified"]) - len(
                                    shown_unverified
                                )
                                if shown_unverified:
                                    detail = ", ".join(shown_unverified)
                                    if extra > 0:
                                        detail += f" (+{extra} more)"
                                else:
                                    shown_failures = vr.failures[:10]
                                    detail = "; ".join(
                                        f.detail for f in shown_failures
                                    )
                                    if len(vr.failures) > len(shown_failures):
                                        detail += f" (+{len(vr.failures) - len(shown_failures)} more)"
                                existing["verifier_feedback"] = (
                                    f"[VERIFIER] Some figures in the previous answer "
                                    f"lacked tool-result provenance. "
                                    f"Failed checks: {checks}. "
                                    f"Unverified figures: {detail}. "
                                    f"To resolve: call the appropriate market data tool "
                                    f"or compute them in execute_python."
                                )
                                conv.session_memory = existing
                                self.db.commit()
                        except Exception:
                            try:
                                self.db.rollback()
                            except Exception:
                                pass
                # Extract session memory at end of turn (F-M4) BEFORE closing
                # turn_log so its telemetry belongs to this turn.
                if self.config.session_memory_enabled and self.conversation_id:
                    try:
                        from app.lib.agent import session_memory

                        fresh_conv = self._load_conversation()
                        prior_summary = None
                        if fresh_conv is not None and isinstance(
                            fresh_conv.session_memory, dict
                        ):
                            prior_summary = fresh_conv.session_memory.get("summary")
                        summary_result = await session_memory.extract_session_summary(
                            tool_results=scratchpad.get_tool_results(),
                            query=query_text,
                            assistant_response=full_response_text,
                            prior_summary=prior_summary,
                            turn_log=turn_log,
                            breaker=llm_breaker,
                        )
                        if (
                            summary_result.outcome is MemoryExtractionOutcome.SUCCESS
                            and summary_result.summary is not None
                        ):
                            session_memory.update_session_memory(
                                self.tool_context.db,
                                conversation_id=self.conversation_id,
                                summary=summary_result.summary.model_dump(),
                            )
                    except Exception as e:
                        logger.debug("Session memory extraction failed: %s", e)
                turn_log.log_turn_end(response_length=len(full_response_text))
                return

            # ── Parse all pending tool calls ────────────────────────────
            parsed_calls = []
            for idx in sorted(pending_tool_calls.keys()):
                tc = pending_tool_calls[idx]
                tool_name = tc["name"]
                tool_use_id = tc["id"]
                # Fail closed on malformed tool arguments (#230 / C117). A
                # truncated or invalid arguments stream must never be coerced to
                # an empty ``{}`` call — in C117 that empty WRITE survived into a
                # doomed pending approval. Require the arguments to decode to a
                # JSON *object*; anything else (a decode error, or a valid
                # scalar/list/null) ends the turn with a typed ``malformed`` event.
                try:
                    tool_input = json.loads(tc["arguments"]) if tc["arguments"] else {}
                except json.JSONDecodeError:
                    tool_input = None
                if not isinstance(tool_input, dict):
                    logger.warning(
                        "Malformed tool arguments for %s — failing closed",
                        tool_name,
                        extra=self._log_extra(iteration),
                    )
                    turn_log.log_context_event(
                        "malformed_tool_args",
                        iteration=iteration,
                        tool=tool_name,
                        reason="tool_arguments",
                    )
                    turn_log.log_turn_end()
                    yield {
                        "type": "malformed",
                        "reason": "tool_arguments",
                        "tool": tool_name,
                    }
                    return
                # Fail closed on a valid-JSON but schema-invalid call (#230 /
                # C117). Truncation or a confused model can drop a required field
                # *or* emit one with the wrong type while the args still parse as
                # a dict — e.g. a save_view with a name but no content (the empty-
                # WRITE class that in C117 dispatched and looped to the iteration
                # limit), or a field typed wrong. Validate the full arguments
                # against the tool's declared input_schema before dispatch: a
                # missing required field or a type/enum violation ends the turn
                # with a typed ``malformed`` event. jsonschema stops at the first
                # error, so map its validator keyword back to the reason.
                # ponytail: compiles the validator per call — cache per tool if a
                # hot loop ever makes it measurable.
                tool_obj = self.registry.get(tool_name)
                if tool_obj:
                    # Enum errors on mutation-classified tools are deferred to the
                    # pre-mutation rule engine so the violated rule is named; READ
                    # tools keep enum validation here (the rule engine skips them).
                    defer_enum = (
                        effective_classification(tool_obj, tool_input)
                        != ToolClassification.READ
                    )
                    validator_class = jsonschema.validators.validator_for(
                        tool_obj.input_schema
                    )
                    validator = validator_class(tool_obj.input_schema)
                    exc = next(
                        (
                            error
                            for error in validator.iter_errors(tool_input)
                            if not (defer_enum and error.validator == "enum")
                        ),
                        None,
                    )
                    if exc is not None:
                        reason = (
                            "missing_required_args"
                            if exc.validator == "required"
                            else "schema_invalid"
                        )
                        logger.warning(
                            "Tool %s failed schema validation (%s) — failing "
                            "closed: %s",
                            tool_name,
                            reason,
                            exc.message,
                            extra=self._log_extra(iteration),
                        )
                        turn_log.log_context_event(
                            "malformed_tool_args",
                            iteration=iteration,
                            tool=tool_name,
                            reason=reason,
                        )
                        turn_log.log_turn_end()
                        yield {
                            "type": "malformed",
                            "reason": reason,
                            "tool": tool_name,
                        }
                        return
                parsed_calls.append(
                    {
                        "idx": idx,
                        "tool_name": tool_name,
                        "tool_use_id": tool_use_id,
                        "tool_input": tool_input,
                    }
                )

            # ── Emit tool_call events for all calls up front ─────────
            for pc in parsed_calls:
                # Resolve activity template (F-L1). resolve_activity_text handles
                # both the single-string form and a composite's per-operation
                # dict (keyed by ``operation``).
                activity_text = None
                tool_obj = self.registry.get(pc["tool_name"])
                if tool_obj:
                    activity_text = resolve_activity_text(tool_obj, pc["tool_input"])

                yield {
                    "type": "tool_call",
                    "tool": pc["tool_name"],
                    "input": pc["tool_input"],
                    "tool_use_id": pc["tool_use_id"],
                    "activity_text": activity_text,
                }

            # ── Pre-process: skill dedup, soft limits, permission ────
            # Results dict keyed by original index position
            results: dict[int, str | None] = {}
            read_batch: list[tuple[int, dict]] = []  # (position, parsed_call)
            serial_queue: list[tuple[int, dict]] = []  # (position, parsed_call)
            suspended_action_id: int | None = None

            for pos, pc in enumerate(parsed_calls):
                tool_name = pc["tool_name"]
                tool_input = pc["tool_input"]

                # Skill deduplication
                if tool_name == "skill":
                    skill_name = tool_input.get("skill", "")
                    if scratchpad.has_executed_skill(skill_name):
                        logger.debug(
                            "Skipping already-executed skill: %s",
                            skill_name,
                            extra=self._log_extra(iteration),
                        )
                        skip_msg = json.dumps(
                            {
                                "status": "already_loaded",
                                "skill": skill_name,
                                "message": f"Skill '{skill_name}' was already loaded in this turn.",
                            }
                        )
                        results[pos] = skip_msg
                        turn_log.log_tool_call(
                            iteration=iteration,
                            tool_name=tool_name,
                            tool_input=tool_input,
                            output=skip_msg,
                            duration_ms=0,
                            success=True,
                            permission="allow",
                            permission_source="dedup",
                        )
                        continue

                # Soft limit check (keyed by tool:operation for composites)
                query_arg = _extract_query_from_args(tool_input)
                tool_key = Scratchpad.tool_call_key(tool_name, tool_input)
                pc["_query_arg"] = query_arg
                pc["_tool_key"] = tool_key
                limit_check = scratchpad.can_call_tool(tool_key, query_arg)
                if limit_check.get("warning"):
                    yield {
                        "type": "tool_limit",
                        "tool": tool_name,
                        "warning": limit_check["warning"],
                        "blocked": False,
                    }

                tool = self.registry.get(tool_name)
                if tool is None:
                    err_msg = f"Unknown tool: {tool_name}"
                    results[pos] = json.dumps({"error": err_msg})
                    tool_breaker.record_failure()
                    turn_log.log_tool_call(
                        iteration=iteration,
                        tool_name=tool_name,
                        tool_input=tool_input,
                        output=results[pos],
                        duration_ms=0,
                        success=False,
                        error=err_msg,
                        permission="deny",
                        permission_source="unknown_tool",
                    )
                    yield {
                        "type": "permission_decision",
                        "tool": tool_name,
                        "decision": "deny",
                        "source": "unknown_tool",
                    }
                    continue

                pc["_tool"] = tool
                classification = effective_classification(tool, tool_input)
                decision = resolve_permission(
                    tool,
                    tool_input,
                    config=self.config.permissions_config,
                    classification=classification,
                )
                pc["_decision"] = decision
                pc["_classification"] = classification

                yield {
                    "type": "permission_decision",
                    "tool": tool_name,
                    "decision": "allow"
                    if isinstance(decision, Allow)
                    else ("ask" if isinstance(decision, Ask) else "deny"),
                    "source": decision.source,
                }

                violation = evaluate_pre_mutation_rules(
                    tool, tool_input, self.tool_context, classification
                )
                if violation is not None:
                    err_msg = (
                        f"Mutation blocked by rule '{violation.rule}': "
                        f"{violation.message}"
                    )
                    results[pos] = json.dumps(
                        {
                            "error": err_msg,
                            "rule": violation.rule,
                        }
                    )
                    tool_breaker.record_failure()
                    turn_log.log_tool_call(
                        iteration=iteration,
                        tool_name=tool_name,
                        tool_input=tool_input,
                        output=results[pos],
                        duration_ms=0,
                        success=False,
                        error=err_msg,
                        permission="deny",
                        permission_source=f"rule:{violation.rule}",
                    )
                    continue

                if isinstance(decision, Deny):
                    err_msg = f"Tool denied: {decision.message}"
                    results[pos] = json.dumps({"error": err_msg})
                    tool_breaker.record_failure()
                    turn_log.log_tool_call(
                        iteration=iteration,
                        tool_name=tool_name,
                        tool_input=tool_input,
                        output=results[pos],
                        duration_ms=0,
                        success=False,
                        error=err_msg,
                        permission="deny",
                        permission_source=getattr(decision, "source", None),
                    )
                elif isinstance(decision, Ask):
                    # Ask must run serially (needs DB interaction)
                    serial_queue.append((pos, pc))
                elif (
                    isinstance(decision, Allow)
                    and classification == ToolClassification.READ
                ):
                    read_batch.append((pos, pc))
                else:
                    # Allow but non-read (WRITE/DESTRUCTIVE) — serial
                    serial_queue.append((pos, pc))

            # ── Execute read batch in parallel ───────────────────────
            if read_batch:
                batch_calls = []
                for _pos, pc in read_batch:
                    tool_input = pc["tool_input"]
                    tool_name = pc["tool_name"]
                    if tool_name == "propose_action" and self.conversation_id:
                        tool_input["_conversation_id"] = self.conversation_id
                    batch_calls.append(
                        {
                            "tool": pc["_tool"],
                            "input": tool_input,
                            "tool_use_id": pc["tool_use_id"],
                        }
                    )

                in_flight_by_idx: dict[int, str] = {
                    idx: pc["tool_name"] for idx, (_pos, pc) in enumerate(read_batch)
                }
                self._in_flight_tools = list(in_flight_by_idx.values())

                def _on_read_complete(
                    batch_idx: int, result_obj, tool_elapsed_ms: int
                ) -> None:
                    in_flight_by_idx.pop(batch_idx, None)
                    self._in_flight_tools = list(in_flight_by_idx.values())
                    pos, _pc = read_batch[batch_idx]
                    result_str = (
                        json.dumps(result_obj.error_payload())
                        if result_obj.is_error
                        else str(result_obj)
                    )
                    perm_decision = _pc.get("_decision")
                    turn_log.log_tool_call(
                        iteration=iteration,
                        tool_name=_pc["tool_name"],
                        tool_input=_pc["tool_input"],
                        output=result_str,
                        duration_ms=tool_elapsed_ms,
                        success=not result_obj.is_error,
                        error=result_obj.error if result_obj.is_error else None,
                        permission="allow"
                        if isinstance(perm_decision, Allow)
                        else None,
                        permission_source=getattr(perm_decision, "source", None),
                    )
                    if result_obj.is_error:
                        tool_breaker.record_failure()
                        results[pos] = json.dumps(result_obj.error_payload())
                        logger.warning(
                            "Tool %s failed: %s",
                            _pc["tool_name"],
                            result_obj.error,
                            extra=self._log_extra(iteration),
                        )
                    else:
                        tool_breaker.record_success()
                        results[pos] = str(result_obj)

                # Drain progress events tools emit while they run (e.g. a
                # delegate_task's subagent steps) so a long tool isn't a black
                # box (#322). ponytail: read batch only — the serial path runs
                # WRITE tools, none of which emit yet.
                holder: dict = {}
                async for tool_event in self._drain_tool_events(
                    execute_tool_batch(
                        batch_calls,
                        self.tool_context,
                        concurrency=self.config.read_concurrency,
                        on_complete=_on_read_complete,
                    ),
                    holder,
                ):
                    yield tool_event
                self._in_flight_tools = []

            # ── Execute serial queue one at a time ───────────────────
            for pos, pc in serial_queue:
                tool_name = pc["tool_name"]
                tool_input = pc["tool_input"]
                tool = pc["_tool"]
                decision = pc["_decision"]

                if isinstance(decision, Ask):
                    from sqlalchemy import and_
                    from app.models.pending_action import PendingAction

                    serial_start = time.monotonic()
                    try:
                        # Match any open (pending) or already-failed request with
                        # the identical payload so we never spawn a duplicate row
                        # or re-propose an action that already failed (#230).
                        trigger = self.tool_context.trigger
                        payload = {
                            "tool_input": tool_input,
                            "trigger": trigger.value if trigger else None,
                        }
                        prior = (
                            self.tool_context.db.query(PendingAction)
                            .filter(
                                and_(
                                    PendingAction.conversation_id
                                    == self.tool_context.conversation_id,
                                    PendingAction.action_type == tool_name,
                                    PendingAction.status.in_(("pending", "failed")),
                                )
                            )
                            .all()
                        )
                        match = next(
                            (a for a in prior if a.action_payload == payload), None
                        )
                        if match is not None and match.status == "failed":
                            # An action that already failed once is terminal —
                            # hand the agent an error, do not re-propose (#230).
                            results[pos] = json.dumps(
                                {
                                    "error": "This action already failed once and will not be retried."
                                }
                            )
                            tool_breaker.record_failure()
                            turn_log.log_tool_call(
                                iteration=iteration,
                                tool_name=tool_name,
                                tool_input=tool_input,
                                output=results[pos],
                                duration_ms=int(
                                    (time.monotonic() - serial_start) * 1000
                                ),
                                success=False,
                                error="already failed",
                                permission="ask",
                                permission_source=getattr(decision, "source", None),
                            )
                            continue  # no row, no suspend on a denied re-proposal
                        if match is not None and match.status == "pending":
                            action = match  # idempotent: reuse the open request
                        else:
                            action = PendingAction(
                                user_id=self.tool_context.user_id,
                                conversation_id=self.tool_context.conversation_id,
                                action_type=tool_name,
                                action_payload=payload,
                                status="pending",
                            )
                            self.tool_context.db.add(action)
                            self.tool_context.db.commit()
                            self.tool_context.db.refresh(action)

                        # Full input rides in `payload` so the frontend can show a
                        # rich preview; the description stays short.
                        description = (
                            f"Agent wants to: {tool_name} with {json.dumps(tool_input)}"
                        )
                        if len(description) > 200:
                            description = description[:197] + "..."
                        yield {
                            "type": "action_proposed",
                            "action_id": action.id,
                            "action_type": tool_name,
                            "description": description,
                            "payload": tool_input,
                        }
                        suspended_action_id = action.id
                        result_str = json.dumps(
                            {
                                "status": "pending_confirmation",
                                "message": f"Action proposed (ID: {action.id}). Waiting for user confirmation.",
                            }
                        )
                        results[pos] = result_str
                        tool_breaker.record_success()
                        turn_log.log_tool_call(
                            iteration=iteration,
                            tool_name=tool_name,
                            tool_input=tool_input,
                            output=result_str,
                            duration_ms=int((time.monotonic() - serial_start) * 1000),
                            success=True,
                            permission="ask",
                            permission_source=getattr(decision, "source", None),
                        )
                    except Exception as tool_err:
                        tool_breaker.record_failure()
                        err_str = json.dumps({"error": str(tool_err)})
                        results[pos] = err_str
                        logger.warning(
                            "Failed to propose action for %s: %s",
                            tool_name,
                            tool_err,
                            extra=self._log_extra(iteration),
                        )
                        turn_log.log_tool_call(
                            iteration=iteration,
                            tool_name=tool_name,
                            tool_input=tool_input,
                            output=err_str,
                            duration_ms=int((time.monotonic() - serial_start) * 1000),
                            success=False,
                            error=str(tool_err),
                            permission="ask",
                            permission_source=getattr(decision, "source", None),
                        )
                else:
                    # Allow — execute immediately
                    serial_start = time.monotonic()
                    self._in_flight_tools = [tool_name]
                    try:
                        if tool_name == "propose_action" and self.conversation_id:
                            tool_input["_conversation_id"] = self.conversation_id
                        result_obj = await execute_tool(
                            tool, tool_input, self.tool_context
                        )
                        # Log state patch if present (F-H2)
                        if result_obj.state_patch is not None:
                            from app.lib.agent import state_log

                            state_log.record(
                                self.tool_context.db,
                                user_id=self.tool_context.user_id,
                                conversation_id=self.conversation_id,
                                action_type=tool_name,
                                before_snapshot=result_obj.state_patch.to_log_dict().get(
                                    "before"
                                ),
                                after_snapshot=result_obj.state_patch.to_log_dict(),
                                source="harness",
                                trigger=self.tool_context.trigger,
                            )
                        result_str = (
                            json.dumps(result_obj.error_payload())
                            if result_obj.is_error
                            else str(result_obj)
                        )
                        results[pos] = result_str
                        if result_obj.is_error:
                            tool_breaker.record_failure()
                        else:
                            tool_breaker.record_success()
                        turn_log.log_tool_call(
                            iteration=iteration,
                            tool_name=tool_name,
                            tool_input=tool_input,
                            output=result_str,
                            duration_ms=int((time.monotonic() - serial_start) * 1000),
                            success=not result_obj.is_error,
                            error=result_obj.error if result_obj.is_error else None,
                            permission="allow",
                            permission_source=getattr(decision, "source", None),
                        )
                    except Exception as tool_err:
                        tool_breaker.record_failure()
                        err_str = json.dumps({"error": str(tool_err)})
                        results[pos] = err_str
                        logger.warning(
                            "Tool %s failed: %s",
                            tool_name,
                            tool_err,
                            extra=self._log_extra(iteration),
                        )
                        turn_log.log_tool_call(
                            iteration=iteration,
                            tool_name=tool_name,
                            tool_input=tool_input,
                            output=err_str,
                            duration_ms=int((time.monotonic() - serial_start) * 1000),
                            success=False,
                            error=str(tool_err),
                            permission="allow",
                            permission_source=getattr(decision, "source", None),
                        )
                    self._in_flight_tools = []

            # ── Emit results in original order ───────────────────────
            for pos, pc in enumerate(parsed_calls):
                result = results.get(pos)
                if result is None:
                    continue  # skipped (e.g. skill dedup)

                tool_name = pc["tool_name"]
                tool_input = pc["tool_input"]
                tool_use_id = pc["tool_use_id"]
                query_arg = pc.get("_query_arg")

                # Record in scratchpad. Every result is saved to disk under a
                # handle; a big one reaches the model as a receipt (#328). The
                # UI event and the verifier below keep the full result.
                tool_key = pc.get("_tool_key") or Scratchpad.tool_call_key(
                    tool_name, tool_input
                )
                scratchpad.record_tool_call(tool_key, query_arg)
                # Never re-spill read_result's own bounded slice into a new
                # receipt handle (prevents infinite receipt loops).
                if tool_name == "read_result":
                    result_handle, model_view = None, result
                else:
                    result_handle, model_view = result_store.store(
                        self.conversation_id, tool_name, tool_input, result
                    )
                scratchpad.add_tool_result(
                    tool_name,
                    tool_input,
                    model_view,
                    tool_use_id=tool_use_id,
                    handle=result_handle,
                )
                # Mirror the parsed envelope into the session registry the
                # end-of-turn verifier reads (#277). Same parse as the scratchpad.
                if tool_use_id:
                    try:
                        session_tool_calls[tool_use_id] = json.loads(result)
                    except (json.JSONDecodeError, TypeError):
                        session_tool_calls[tool_use_id] = result

                # propose_action event
                if tool_name == "propose_action":
                    try:
                        result_data = (
                            json.loads(result) if isinstance(result, str) else result
                        )
                        if isinstance(result_data, dict) and result_data.get(
                            "requires_confirmation"
                        ):
                            yield {
                                "type": "action_proposed",
                                "action_id": result_data["pending_action_id"],
                                "description": result_data["description"],
                                "action_type": result_data["action_type"],
                                "payload": tool_input,
                            }
                    except (json.JSONDecodeError, KeyError):
                        pass

                tool_def = self.registry.get(tool_name)
                # A composite tool resolves its render hint per operation; a
                # simple tool falls through to its static render_hint.
                dyn_hint = getattr(tool_def, "dynamic_render_hint", None)
                render_hint = (
                    dyn_hint(tool_input)
                    if dyn_hint is not None
                    else getattr(tool_def, "render_hint", None)
                )
                yield {
                    "type": "tool_result",
                    "tool": tool_name,
                    "output": result,
                    "tool_use_id": tool_use_id,
                    "render_hint": render_hint,
                    "handle": result_handle,
                }
                notice = _missing_config_notice(tool_name, result)
                if notice:
                    yield notice

            # ── Suspend if this iteration proposed an Ask action ──────
            # An interactive Ask parks the turn until exactly one
            # resolution resumes it (via resume_context). Do NOT rebuild
            # the prompt or call the model again (#230, C117 cascade).
            if suspended_action_id is not None:
                turn_log.log_context_event(
                    "waiting_for_action",
                    iteration=iteration,
                    action_id=suspended_action_id,
                )
                turn_log.log_turn_end()
                yield {
                    "type": "waiting_for_action",
                    "action_id": suspended_action_id,
                }
                return

            # Circuit breaker check after processing all tool calls
            if breakers.any_tripped():
                turn_log.log_context_event("breaker_tripped", iteration=iteration)
                turn_log.log_turn_end()
                yield {
                    "type": "error",
                    "message": "Too many tool failures — stopping to avoid a loop.",
                }
                return

            # Context threshold management — adapt to smaller model windows too.
            from app.lib.agent.compaction import should_compact, compact_context

            effective_threshold = min(
                self.config.context_threshold,
                max(8_000, int(self._model_context_window() * 0.6)),
            )

            def _current_tokens() -> int:
                return scratchpad.estimate_tokens(
                    self.system_prompt,
                    query_text,
                    model=self.model,
                    prior_messages=context_messages,
                    tools=all_tool_schemas,
                )

            token_count = _current_tokens()
            if should_compact(
                token_count=token_count, threshold=effective_threshold
            ):
                await run_hooks(
                    "pre_compaction",
                    {
                        "conversation_id": self.conversation_id,
                        "token_count": token_count,
                        "threshold": effective_threshold,
                    },
                )
                result = compact_context(
                    scratchpad=scratchpad,
                    token_count=token_count,
                    threshold=effective_threshold,
                    keep_tool_uses=self.config.keep_tool_uses,
                    recheck_tokens=_current_tokens,
                )
                if result["cleared"] > 0:
                    kept = result.get("kept", self.config.keep_tool_uses)
                    turn_log.log_context_event(
                        "compaction",
                        tier=result["tier"],
                        cleared=result["cleared"],
                        kept=kept,
                    )
                    yield {
                        "type": "context_cleared",
                        "cleared_count": result["cleared"],
                        "kept_count": kept,
                        "tier": result["tier"],
                    }

            # Rebuild iteration prompt with accumulated tool results
            current_prompt = build_iteration_prompt(
                query_text,
                scratchpad.get_tool_results(),
                scratchpad.format_tool_usage_for_prompt(),
            )
            overflow_retries = 0  # reset on successful iteration

            logger.debug(
                "Iteration complete, prompt[:200]: %s",
                current_prompt[:200],
                extra=self._log_extra(iteration),
            )

        # Iteration cap reached
        turn_log.log_context_event("iteration_limit", max=self.config.max_iterations)
        turn_log.log_turn_end()
        yield {
            "type": "error",
            "message": f"Iteration limit ({self.config.max_iterations}) reached — stopping agent loop.",
        }





def _extract_query_from_args(args: dict) -> str | None:
    """Extract a query string from tool input args for similarity tracking."""
    return extract_query_arg(args)


_LONG_TERM_FACT_PROMPT = (
    "Extract durable, long-term facts about the USER from this conversation.\n"
    'Return JSON: {"facts": [{"fact_type": "...", "content": "..."}]}\n'
    "fact_type must be one of: preference, portfolio, strategy, risk_tolerance.\n"
    "Rules:\n"
    "- ONLY extract clear, durable facts explicitly stated by the USER.\n"
    "- NEVER infer holdings or preferences merely because the user asked about a ticker or topic in passing.\n"
    "- NEVER extract market data, prices, or opinions stated by the Assistant.\n"
    "- Return {\"facts\": []} if the user did not disclose a durable personal fact.\n"
    'Positive example: User says "I never buy airlines and keep 20% in cash" -> '
    '{"facts": [{"fact_type": "preference", "content": "Never buys airline stocks"}, '
    '{"fact_type": "strategy", "content": "Maintains a 20% cash allocation"}]}\n'
    'Negative example: User says "What is NVDA\'s P/E?" -> {"facts": []}'
)


async def extract_memory_facts(
    content: str,
    user_id: int,
    *,
    conversation_id: int | None = None,
    turn_log: "TurnLogger | None" = None,
) -> MemoryExtractionResult:
    """Extract long-term facts from a conversation using a cheap model call.

    Returns a typed :class:`MemoryExtractionResult`. Only a ``success`` outcome
    carries persistable facts; ``no-facts`` is an intentional empty result and
    every other outcome is a non-fatal failure. The call never raises — memory
    extraction must not break the chat response, and only complete,
    schema-valid results may be persisted (#236).
    """
    api_key = _get_api_key_for_model(MEMORY_EXTRACTION_MODEL)
    if not api_key:
        result = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            reason="no_api_key",
        )
        record_memory_telemetry(turn_log, conversation_id, result, duration_ms=0)
        return result

    start = time.monotonic()
    try:
        response = await nonstream_completion_with_retry(
            litellm.acompletion,
            {
                "model": MEMORY_EXTRACTION_MODEL,
                "max_tokens": 500,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": _LONG_TERM_FACT_PROMPT,
                    },
                    {"role": "user", "content": content},
                ],
                "api_key": api_key,
                "stream": False,
                **_api_base_kwargs(MEMORY_EXTRACTION_MODEL),
            },
            logger=logger,
            operation="memory-facts",
            turn_log=turn_log,
            timeout_seconds=min(settings.LLM_OVERALL_TIMEOUT_SECONDS, 30.0),
        )
        result = validate_long_term_facts(response)
        fill_cost_fallback(
            result,
            cost_per_token_fn=cost_per_token,
            model=MEMORY_EXTRACTION_MODEL,
        )
    except Exception as e:  # non-fatal: never break the chat response
        logger.warning("Memory fact extraction call failed: %s", e)
        result = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            reason="exception",
        )

    record_memory_telemetry(
        turn_log,
        conversation_id,
        result,
        duration_ms=int((time.monotonic() - start) * 1000),
    )
    return result

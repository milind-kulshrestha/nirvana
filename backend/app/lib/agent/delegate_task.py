"""delegate_task — isolated READ-only subagents, sync batch (issue #130, epic #126 P4).

Fan research out instead of running it serially through one context window. Each
child runs its own bounded, non-streaming agent loop with:

- a **READ-only** toolset (WRITE/DESTRUCTIVE tools are never registered for it,
  so a child cannot mutate app state in v1);
- its **own scratchpad** (``conv_{child_id}.jsonl``) — working memory never
  bleeds into the parent;
- its **own TurnLogger** — the child run is visible in the turn logs.

The parent receives **only** each child's final summary. Intermediate tool
calls stay inside the child. Batch mode runs children in parallel behind a
concurrency cap of 3.

v1 is **sync-batch only**: the parent fires children, awaits them, and gets
their summaries. The ``background=true`` async re-entry rail is deferred to a
follow-up (per the locked contract).
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.lib.agent import permissions, result_store
from app.lib.agent.prompts import build_iteration_prompt, system_layer
from app.lib.agent.result_models import DelegateTaskResult
from app.lib.agent.scratchpad import Scratchpad
from app.lib.agent.tool_adapter import (
    anthropic_tools_to_openai,
    convert_messages_to_openai,
)
from app.lib.agent.tool_executor import execute_tool
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.turn_logger import TurnLogger

logger = logging.getLogger(__name__)

# Contract-locked: at most 3 children in flight at once.
CONCURRENCY_CAP = 3
# Bound each child's loop so a runaway plan can't burn unbounded spend.
_MAX_CHILD_ITERATIONS = 8
# Wall-clock budget per child (seconds); a stuck call ends the child, not the
# parent turn (#321). Overridable via config key ``delegate_child_timeout_s``.
CHILD_BUDGET_S = 120.0
# Cap on scratchpad text handed back when a child times out.
_PARTIAL_FINDINGS_CHARS = 3000
# Child conversation ids live in their own high range so they never collide with
# real conversation ids in the shared logs/scratchpad dirs.
_CHILD_ID_BASE = 900_000
_CHILD_ID_SEQ = itertools.count(1)


def _next_child_id() -> int:
    """Monotonic process-unique child ID in the 900k+ range (never collides)."""
    return _CHILD_ID_BASE + ((int(time.time() * 1000) % 90_000) * 100) + (
        next(_CHILD_ID_SEQ) % 100
    )


def _open_child_db_session(parent_db: Any):
    """Create an isolated SQLAlchemy Session for a child coroutine when backed
    by a real engine; returns ``(session, should_close)``. Keeps Mock DBs in tests."""
    get_bind = getattr(parent_db, "get_bind", None)
    if callable(get_bind):
        try:
            from sqlalchemy.orm import Session, sessionmaker

            if isinstance(parent_db, Session):
                bind = get_bind()
                if bind is not None:
                    return sessionmaker(
                        autocommit=False, autoflush=False, bind=bind
                    )(), True
        except Exception:
            pass
    return parent_db, False

_CompletionFn = Callable[..., Awaitable[Any]]

# Never offered to a child, whatever their classification says:
# - delegate_task: delegation is one level deep in v1 (no grandchildren);
# - remember_fact: a mutation whose dynamic READ only means "auto-allow" (#128).
_CHILD_EXCLUDED = frozenset({"delegate_task", "remember_fact"})


def _gate_read_only(tool: Tool) -> Tool:
    """A copy of a per-invocation-classified tool that runs only READ calls.

    Composite domain tools (stocks, macro, watchlist, ...) and execute_python
    decide their class from the input. Excluding them left children with no
    market data at all (C188, #320); instead each call is classified and a
    non-READ one is refused before the real handler runs.
    """
    classify = tool.dynamic_classification
    inner = tool.handler

    async def handler(tool_input: dict, ctx: ToolContext) -> ToolResult:
        if classify(tool_input or {}) != ToolClassification.READ:
            return ToolResult(
                error=(
                    f"This {tool.name} call is not available to a subagent "
                    "(read-only toolset)."
                )
            )
        return await inner(tool_input, ctx)

    return replace(tool, classification=ToolClassification.READ, handler=handler)


def read_only_registry() -> ToolRegistry:
    """A frozen registry a child can't mutate app state through.

    Static READ tools go in as-is; WRITE/DESTRUCTIVE tools are never present.
    A tool classified per invocation (``dynamic_classification``) goes in
    gated: each call runs only if it classifies READ.
    """
    from app.lib.agent.builtin_tools import build_builtin_registry

    full = build_builtin_registry()
    reg = ToolRegistry()
    for name in full.names:
        if name in _CHILD_EXCLUDED:
            continue
        tool = full.get(name)
        if tool.dynamic_classification is not None:
            reg.register(_gate_read_only(tool))
        elif tool.classification == ToolClassification.READ:
            reg.register(tool)
    reg.freeze()
    return reg


def _emit(ctx: ToolContext, event: dict) -> None:
    emit = getattr(ctx, "emit", None)
    if emit is not None:
        emit(event)


def _extract_tool_calls(message: Any) -> tuple[list[dict], str | None]:
    """Pull tool calls off a non-streaming LiteLLM message into plain dicts.

    Returns ``(calls, error)``. Malformed JSON arguments fail closed instead of
    being coerced to ``{}``.
    """
    calls = []
    for tc in getattr(message, "tool_calls", None) or []:
        raw_args = tc.function.arguments
        if raw_args:
            try:
                args = json.loads(raw_args)
            except (json.JSONDecodeError, TypeError):
                return [], f"Malformed tool arguments for {tc.function.name}"
            if not isinstance(args, dict):
                return [], f"Malformed tool arguments for {tc.function.name}"
        else:
            args = {}
        calls.append({"id": tc.id, "name": tc.function.name, "input": args})
    return calls, None


async def run_child(
    goal: str,
    context: str,
    *,
    registry: ToolRegistry,
    ctx: ToolContext,
    model: str,
    completion: _CompletionFn,
    child_id: int,
    api_key: str | None = None,
    base_url: str | None = None,
    log_dir: Path | None = None,
    scratchpad_dir: Path | None = None,
    max_iterations: int = _MAX_CHILD_ITERATIONS,
    budget_s: float = CHILD_BUDGET_S,
    index: int = 0,
) -> str:
    """Run one isolated child agent loop and return its final summary text.

    ``completion`` is injected (``litellm.acompletion`` in production, a fake in
    tests) so the whole loop is testable without a provider. The whole run is
    bounded by ``budget_s``: a stuck provider or tool call ends the child with
    its findings so far instead of hanging the parent turn (#321, C188).
    """
    # Shared read-only stable layer: tool policy, data freshness and data-limit
    # rules apply to children without write-tool noise, plus today's date so
    # time-relative queries ("recent", "YTD", "latest 10-K") stay grounded.
    from datetime import date

    today = date.today().strftime("%B %d, %Y")
    system_prompt = (
        "You are a focused research subagent. Work the single goal below using "
        "the read-only tools available, then write a concise summary of your "
        "findings. Do not ask questions; you cannot mutate any state. Tools or "
        "operations that write are refused for you.\n"
        "End your summary with a short `Handles & Gaps:` line listing the "
        "result handles you created (e.g. `r3`, `r4`), exact date spans / "
        "`as_of` timestamps, and any missing, proxied, or errored data so the "
        "parent analyst can compute directly on your handles without re-fetching.\n\n"
        + system_layer(read_only=True)
        + f"\n\nCurrent date: {today}"
    )
    query = goal if not context else f"{goal}\n\nContext:\n{context}"

    scratchpad = Scratchpad(
        query, conversation_id=child_id, scratchpad_dir=scratchpad_dir
    )
    turn_log = TurnLogger(child_id, log_dir=log_dir)
    turn_log.log_turn_start(query=query, model=model, agent_slug="delegate_child")

    tool_schemas = registry.to_api_schemas()
    openai_tools = anthropic_tools_to_openai(tool_schemas) if tool_schemas else []
    deadline = time.monotonic() + budget_s

    def step(status: str, **extra: Any) -> None:
        # UI-only progress (#322): never added to the parent's context.
        _emit(ctx, {"type": "subagent_step", "child": index, "goal": goal,
                    "status": status, **extra})

    step("started")

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise asyncio.TimeoutError
        return left

    final_text = ""
    try:
        for iteration in range(1, max_iterations + 1):
            prompt = build_iteration_prompt(
                query,
                scratchpad.get_tool_results(),
                scratchpad.format_tool_usage_for_prompt(),
            )
            messages = convert_messages_to_openai(
                [{"role": "user", "content": prompt}], system_prompt
            )
            kwargs: dict = {
                "model": model,
                "messages": messages,
                "stream": False,
                "num_retries": 0,
            }
            try:
                from app.lib.agent.harness import _required_output_limit

                output_limit = _required_output_limit(model)
                if output_limit is not None:
                    kwargs["max_tokens"] = output_limit
            except Exception:
                pass
            if api_key:
                kwargs["api_key"] = api_key
            if base_url:
                kwargs["api_base"] = base_url
                if not api_key:
                    kwargs["api_key"] = "local"
            if openai_tools:
                kwargs["tools"] = openai_tools
                kwargs["tool_choice"] = "auto"

            llm_start = time.monotonic()
            step("thinking")
            kwargs["timeout"] = remaining()
            try:
                response = await asyncio.wait_for(
                    completion(**kwargs), timeout=kwargs["timeout"]
                )
            except asyncio.TimeoutError:
                raise  # the budget, handled below — not a provider failure
            except Exception as exc:  # noqa: BLE001 — surface as summary, never crash parent
                from app.lib.agent.llm_retry import classify_failure, log_attempt

                turn_log.log_llm_call(
                    iteration=iteration,
                    input_tokens=None,
                    output_tokens=None,
                    cost_usd=None,
                    duration_ms=int((time.monotonic() - llm_start) * 1000),
                    finish_reason=None,
                    status="interrupted",
                )
                log_attempt(
                    logger,
                    attempt=1,
                    failure_class=classify_failure(exc),
                    backoff_seconds=None,
                    data_started=False,
                    outcome="failed",
                    turn_log=turn_log,
                    error=exc,
                )
                logger.warning("delegate child %s LLM call failed: %s", child_id, exc)
                final_text = f"[child failed: {exc}]"
                break

            choices = getattr(response, "choices", None) or []
            if not choices:
                final_text = "[child failed: empty model response]"
                break
            message = choices[0].message
            finish_reason = getattr(choices[0], "finish_reason", None)
            usage = getattr(response, "usage", None)
            hidden = getattr(response, "_hidden_params", None) or {}
            child_cost = hidden.get("response_cost")
            if child_cost is None and usage is not None:
                child_cost = getattr(usage, "cost", None)
            if child_cost is None and usage is not None:
                try:
                    from app.lib.agent.models import cost_per_token

                    p_cost, c_cost = cost_per_token(
                        model=model,
                        prompt_tokens=getattr(usage, "prompt_tokens", None) or 0,
                        completion_tokens=getattr(usage, "completion_tokens", None) or 0,
                    )
                    child_cost = (p_cost or 0.0) + (c_cost or 0.0)
                except Exception:
                    child_cost = None
            turn_log.log_llm_call(
                iteration=iteration,
                input_tokens=getattr(usage, "prompt_tokens", None),
                output_tokens=getattr(usage, "completion_tokens", None),
                cost_usd=child_cost,
                duration_ms=int((time.monotonic() - llm_start) * 1000),
                finish_reason=finish_reason,
                usage=usage,
            )

            tool_calls, tc_error = _extract_tool_calls(message)
            if tc_error is not None:
                final_text = f"[child failed: {tc_error}]"
                break
            if not tool_calls:
                final_text = (message.content or "").strip()
                if finish_reason and finish_reason not in ("stop",):
                    final_text = (
                        f"[child response truncated ({finish_reason})]\n{final_text}"
                        if final_text
                        else f"[child response truncated ({finish_reason})]"
                    )
                break

            for call in tool_calls:
                tool = registry.get(call["name"])
                tool_start = time.monotonic()
                if tool is None:
                    # READ-only pool: an unavailable tool is the isolation
                    # guarantee working, not an error to escalate. Feed it back
                    # so the child re-plans within its allowed toolset.
                    result_text = (
                        f"Tool '{call['name']}' is not available to a subagent "
                        "(read-only toolset)."
                    )
                    ok = False
                    err = result_text
                else:
                    decision = permissions.resolve(
                        tool, call["input"], config=ctx.permissions_config
                    )
                    if isinstance(decision, permissions.Deny):
                        result_text = f"Error: Tool denied: {decision.message}"
                        ok = False
                        err = decision.message
                    else:
                        result = await asyncio.wait_for(
                            execute_tool(tool, call["input"], ctx), timeout=remaining()
                        )
                        result_text = str(result)
                        ok = not result.is_error
                        err = result.error
                step("tool", tool=call["name"], ok=ok)
                if not ok:
                    from app.lib.agent.harness import _missing_config_notice

                    notice = _missing_config_notice(
                        call["name"], json.dumps({"error": err})
                    )
                    if notice:
                        _emit(ctx, notice)
                scratchpad.record_tool_call(
                    Scratchpad.tool_call_key(call["name"], call["input"])
                )
                # Saved under the parent conversation, so the parent can load a
                # child's data by handle too (#328).
                child_handle, child_view = result_store.store(
                    getattr(ctx, "conversation_id", None),
                    call["name"],
                    call["input"],
                    result_text,
                )
                scratchpad.add_tool_result(
                    call["name"],
                    call["input"],
                    child_view,
                    handle=child_handle,
                )
                turn_log.log_tool_call(
                    iteration=iteration,
                    tool_name=call["name"],
                    tool_input=call["input"],
                    output=result_text,
                    duration_ms=int((time.monotonic() - tool_start) * 1000),
                    success=ok,
                    error=err,
                )
        else:
            # Loop exhausted without a plain-text answer.
            final_text = (
                final_text or "[child reached iteration limit without a summary]"
            )
    except asyncio.TimeoutError:
        step("timed_out")
        turn_log.log_context_event("child_timeout", budget_s=budget_s)
        findings = scratchpad.get_tool_results()[:_PARTIAL_FINDINGS_CHARS]
        final_text = f"[child timed out after {budget_s:g}s; findings so far]\n{findings}"
    except asyncio.CancelledError:
        turn_log.log_context_event("cancelled")
        raise
    else:
        step("failed" if final_text.startswith("[child failed") else "done")
    finally:
        # Always close the child's turn — on timeout and on cancel too — so a
        # stopped delegation never leaves a turn without turn_end (C188).
        turn_log.log_turn_end(response_length=len(final_text))
    return final_text or "[child produced no summary]"


def _normalize_tasks(tool_input: dict) -> list[dict] | str:
    """Accept a single {goal, context} or a batch {tasks: [...]}. Returns error str on bad input."""
    tool_input = tool_input or {}
    if "tasks" in tool_input:
        tasks = tool_input.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            return "delegate_task requires a non-empty 'tasks' list."
        norm = []
        for t in tasks:
            goal = (t or {}).get("goal")
            if not goal or not str(goal).strip():
                return "each task requires a non-empty 'goal'."
            norm.append({"goal": str(goal), "context": str(t.get("context") or "")})
        return norm
    goal = tool_input.get("goal")
    if not goal or not str(goal).strip():
        return "delegate_task requires a non-empty 'goal' (or a 'tasks' list)."
    return [{"goal": str(goal), "context": str(tool_input.get("context") or "")}]


_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "goal": {
            "type": "string",
            "description": "The single research goal for one subagent.",
        },
        "context": {
            "type": "string",
            "description": "Optional background the subagent needs to do the work.",
        },
        "tasks": {
            "type": "array",
            "description": (
                "Batch mode: run several subagents in parallel. Each item has a "
                "'goal' and optional 'context'. Prefer this over many serial "
                "goals when the work fans out (e.g. one ticker per subagent)."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string"},
                    "context": {"type": "string"},
                },
                "required": ["goal"],
            },
        },
    },
}


def build_delegate_task_tool(
    *,
    registry: ToolRegistry | None = None,
    completion: _CompletionFn | None = None,
    scratchpad_dir: Path | None = None,
    child_budget_s: float | None = None,
) -> Tool:
    """Build the parent-facing ``delegate_task`` tool.

    ``registry`` and ``completion`` are injectable for tests; production resolves
    the READ-only builtin pool and ``litellm.acompletion`` lazily.
    """

    async def handler(tool_input: dict, ctx: ToolContext) -> ToolResult:
        tasks = _normalize_tasks(tool_input)
        if isinstance(tasks, str):
            return ToolResult(error=tasks)

        child_registry = registry or read_only_registry()

        from app.config import settings

        # Children run on the parent turn's model (#320), falling back to settings.DEFAULT_MODEL.
        model = ctx.model or settings.DEFAULT_MODEL
        if completion is not None:
            completion_fn = completion
            api_key = None
            base_url = None
        else:
            import litellm

            from app.lib.agent.harness import (
                _get_api_key_for_model,
                _get_base_url_for_model,
            )

            completion_fn = litellm.acompletion
            api_key = _get_api_key_for_model(model)
            base_url = _get_base_url_for_model(model)

        if child_budget_s is not None:
            budget = child_budget_s
        else:
            from app.lib.config_manager import config_manager

            budget = float(
                config_manager.get("delegate_child_timeout_s", CHILD_BUDGET_S)
            )

        sem = asyncio.Semaphore(CONCURRENCY_CAP)

        async def _run_one(index: int, task: dict) -> dict:
            async with sem:
                child_db, should_close = _open_child_db_session(ctx.db)
                child_ctx = replace(ctx, db=child_db) if should_close else ctx
                try:
                    summary = await run_child(
                        goal=task["goal"],
                        context=task["context"],
                        registry=child_registry,
                        ctx=child_ctx,
                        model=model,
                        completion=completion_fn,
                        child_id=_next_child_id(),
                        api_key=api_key,
                        base_url=base_url,
                        scratchpad_dir=scratchpad_dir,
                        budget_s=budget,
                        index=index,
                    )
                finally:
                    if should_close:
                        try:
                            child_db.close()
                        except Exception:
                            pass
            return {"goal": task["goal"], "summary": summary}

        raw_results = await asyncio.gather(
            *(_run_one(i, t) for i, t in enumerate(tasks)),
            return_exceptions=True,
        )
        results = []
        for task, item in zip(tasks, raw_results):
            if isinstance(item, asyncio.CancelledError):
                raise item
            if isinstance(item, BaseException):
                logger.warning("delegate child raised unhandled error: %s", item)
                results.append(
                    {"goal": task["goal"], "summary": f"[child failed: {item}]"}
                )
            else:
                results.append(item)
        return ToolResult(output={"results": results})

    return Tool(
        name="delegate_task",
        description=(
            "Delegate research to isolated read-only subagents. Give one 'goal' "
            "(with optional 'context'), or a 'tasks' list to fan the work out in "
            "parallel (e.g. one subagent per ticker). Each subagent works in its "
            "own context and returns only a summary — its intermediate tool calls "
            "never enter yours. Subagents cannot mutate app state."
        ),
        input_schema=_INPUT_SCHEMA,
        result_model=DelegateTaskResult,
        classification=ToolClassification.READ,
        handler=handler,
        display_name="Delegate research",
    )

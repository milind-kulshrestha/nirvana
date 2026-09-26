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
import json
import logging
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.lib.agent.prompts import build_iteration_prompt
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
# Child conversation ids live in their own high range so they never collide with
# real conversation ids in the shared logs/scratchpad dirs.
_CHILD_ID_BASE = 900_000

_CompletionFn = Callable[..., Awaitable[Any]]


def read_only_registry() -> ToolRegistry:
    """A frozen registry containing only READ-classified builtin tools.

    Filtering to READ is what makes a child unable to mutate app state in v1:
    the WRITE/DESTRUCTIVE tools are simply never present in its pool. A tool
    whose classification is decided per-invocation (``dynamic_classification``,
    e.g. execute_python) is excluded too — its static class is WRITE and we
    can't prove READ-only without running it.
    """
    from app.lib.agent.builtin_tools import build_builtin_registry

    full = build_builtin_registry()
    reg = ToolRegistry()
    for name in full.names:
        # A child cannot spawn grandchildren: delegate_task is READ-classified
        # but excluded so delegation is one level deep in v1.
        if name == "delegate_task":
            continue
        tool = full.get(name)
        if (
            tool.classification == ToolClassification.READ
            and tool.dynamic_classification is None
        ):
            reg.register(tool)
    reg.freeze()
    return reg


def _extract_tool_calls(message: Any) -> list[dict]:
    """Pull tool calls off a non-streaming LiteLLM message into plain dicts."""
    calls = []
    for tc in getattr(message, "tool_calls", None) or []:
        try:
            args = json.loads(tc.function.arguments) if tc.function.arguments else {}
        except (json.JSONDecodeError, TypeError):
            args = {}
        calls.append({"id": tc.id, "name": tc.function.name, "input": args})
    return calls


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
    log_dir: Path | None = None,
    scratchpad_dir: Path | None = None,
    max_iterations: int = _MAX_CHILD_ITERATIONS,
) -> str:
    """Run one isolated child agent loop and return its final summary text.

    ``completion`` is injected (``litellm.acompletion`` in production, a fake in
    tests) so the whole loop is testable without a provider.
    """
    system_prompt = (
        "You are a focused research subagent. Work the single goal below using "
        "the read-only tools available, then write a concise summary of your "
        "findings. Do not ask questions; you cannot mutate any state."
    )
    query = goal if not context else f"{goal}\n\nContext:\n{context}"

    scratchpad = Scratchpad(
        query, conversation_id=child_id, scratchpad_dir=scratchpad_dir
    )
    turn_log = TurnLogger(child_id, log_dir=log_dir)
    turn_log.log_turn_start(query=query, model=model, agent_slug="delegate_child")

    tool_schemas = registry.to_api_schemas()
    openai_tools = anthropic_tools_to_openai(tool_schemas) if tool_schemas else []

    final_text = ""
    for iteration in range(1, max_iterations + 1):
        prompt = build_iteration_prompt(
            query,
            scratchpad.get_tool_results(),
            scratchpad.format_tool_usage_for_prompt(),
        )
        messages = convert_messages_to_openai(
            [{"role": "user", "content": prompt}], system_prompt
        )
        kwargs: dict = {"model": model, "messages": messages, "stream": False}
        if api_key:
            kwargs["api_key"] = api_key
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        llm_start = time.monotonic()
        try:
            response = await completion(**kwargs)
        except Exception as exc:  # noqa: BLE001 — surface as summary, never crash parent
            logger.warning("delegate child %s LLM call failed: %s", child_id, exc)
            final_text = f"[child failed: {exc}]"
            break

        message = response.choices[0].message
        usage = getattr(response, "usage", None)
        turn_log.log_llm_call(
            iteration=iteration,
            input_tokens=getattr(usage, "prompt_tokens", None),
            output_tokens=getattr(usage, "completion_tokens", None),
            cost_usd=None,
            duration_ms=int((time.monotonic() - llm_start) * 1000),
            finish_reason=getattr(response.choices[0], "finish_reason", None),
        )

        tool_calls = _extract_tool_calls(message)
        if not tool_calls:
            final_text = (message.content or "").strip()
            break

        for call in tool_calls:
            tool = registry.get(call["name"])
            tool_start = time.monotonic()
            if tool is None:
                # READ-only pool: an unavailable tool is the isolation guarantee
                # working, not an error to escalate. Feed it back so the child
                # re-plans within its allowed toolset.
                result_text = (
                    f"Tool '{call['name']}' is not available to a subagent "
                    "(read-only toolset)."
                )
                ok = False
                err = result_text
            else:
                result = await execute_tool(tool, call["input"], ctx)
                result_text = str(result)
                ok = not result.is_error
                err = result.error
            scratchpad.record_tool_call(call["name"])
            scratchpad.add_tool_result(call["name"], call["input"], result_text)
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
        final_text = final_text or "[child reached iteration limit without a summary]"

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

        if completion is not None:
            from app.lib.agent.models import DEFAULT_MODEL

            completion_fn = completion
            model = DEFAULT_MODEL
            api_key = None
        else:
            import litellm

            from app.lib.agent.harness import (
                DEFAULT_MODEL,
                _get_api_key_for_model,
            )

            completion_fn = litellm.acompletion
            model = DEFAULT_MODEL
            api_key = _get_api_key_for_model(model)

        # Distinct child ids per invocation so parallel children never share a
        # scratchpad/log file. Salt with the wall clock so overlapping parent
        # turns don't collide either.
        salt = _CHILD_ID_BASE + (int(time.time() * 1000) % 90_000) * 10

        sem = asyncio.Semaphore(CONCURRENCY_CAP)

        async def _run_one(index: int, task: dict) -> dict:
            async with sem:
                summary = await run_child(
                    goal=task["goal"],
                    context=task["context"],
                    registry=child_registry,
                    ctx=ctx,
                    model=model,
                    completion=completion_fn,
                    child_id=salt + index,
                    api_key=api_key,
                    scratchpad_dir=scratchpad_dir,
                )
            return {"goal": task["goal"], "summary": summary}

        results = await asyncio.gather(*(_run_one(i, t) for i, t in enumerate(tasks)))
        return ToolResult(output={"results": list(results)})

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

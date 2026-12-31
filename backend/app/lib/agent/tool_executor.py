"""Parallel tool executor for the agent harness (F-H1).

Groups read-only calls and runs them via asyncio.gather with a
semaphore-based concurrency limit. Results are returned in the
same order as the input calls.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from pydantic import ValidationError

from app.lib.agent.result_models import UntypedToolResult
from app.lib.agent.tool_protocol import Tool, ToolContext, ToolResult

logger = logging.getLogger(__name__)

# Default concurrency for read batches (matches FMP rate-limit headroom)
DEFAULT_CONCURRENCY = 4


def _invalid_result(
    tool: Tool, message: str, details: list[dict[str, str]]
) -> ToolResult:
    fields = ", ".join(detail["field"] for detail in details)
    return ToolResult(
        error=(
            f"Tool '{getattr(tool, 'name', 'unknown')}' returned an invalid result "
            f"at: {fields}. {message}"
        ),
        error_code="invalid_tool_result",
        error_details=details,
    )


def _validation_details(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "field": ".".join(str(part) for part in error["loc"]) or "output",
            "type": error["type"],
            "message": error["msg"],
        }
        for error in exc.errors(include_url=False, include_context=False, include_input=False)
    ]


async def execute_tool(tool: Tool, tool_input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.agent.hooks import run_hooks

    tool_name = getattr(tool, "name", "unknown")
    conv_id = getattr(ctx, "conversation_id", None)

    pre = await run_hooks(
        "pre_tool_use",
        {"conversation_id": conv_id, "tool_input": tool_input},
        tool_name=tool_name,
    )
    if pre.blocked:
        return ToolResult(
            error=pre.reason or f"Tool '{tool_name}' blocked by pre_tool_use hook.",
            error_code="hook_blocked",
        )
    if pre.updated_input is not None:
        tool_input = pre.updated_input

    try:
        result = await tool.handler(tool_input, ctx)
    except Exception as exc:
        logger.warning("Tool %s failed: %s", tool_name, exc)
        # Keep the shared SQLAlchemy session out of PendingRollbackError state.
        db = getattr(ctx, "db", None)
        rollback = getattr(db, "rollback", None)
        if callable(rollback):
            try:
                rollback()
            except Exception:
                pass
        result = ToolResult(error=str(exc), error_code="tool_execution_error")
        await run_hooks(
            "post_tool_use",
            {
                "conversation_id": conv_id,
                "tool_input": tool_input,
                "is_error": True,
                "error": result.error,
            },
            tool_name=tool_name,
        )
        return result

    if not isinstance(result, ToolResult):
        invalid = _invalid_result(
            tool,
            "Handlers must return ToolResult.",
            [
                {
                    "field": "result",
                    "type": "tool_result_type",
                    "message": f"Expected ToolResult, got {type(result).__name__}",
                }
            ],
        )
        logger.warning("Tool %s returned invalid type: %s", tool_name, type(result).__name__)
        await run_hooks(
            "post_tool_use",
            {
                "conversation_id": conv_id,
                "tool_input": tool_input,
                "is_error": True,
                "error": invalid.error,
            },
            tool_name=tool_name,
        )
        return invalid

    if result.is_error:
        await run_hooks(
            "post_tool_use",
            {
                "conversation_id": conv_id,
                "tool_input": tool_input,
                "is_error": True,
                "error": result.error,
            },
            tool_name=tool_name,
        )
        return result

    result_model = getattr(tool, "result_model", UntypedToolResult)
    try:
        validated = result_model.model_validate(result.output, strict=True)
    except ValidationError as exc:
        details = _validation_details(exc)
        invalid = _invalid_result(tool, "Result schema validation failed.", details)
        logger.warning("Tool %s result schema invalid: %s", tool_name, invalid.error)
        await run_hooks(
            "post_tool_use",
            {
                "conversation_id": conv_id,
                "tool_input": tool_input,
                "is_error": True,
                "error": invalid.error,
            },
            tool_name=tool_name,
        )
        return invalid
    except (TypeError, ValueError) as exc:
        invalid = _invalid_result(
            tool,
            "Result schema validation failed.",
            [
                {
                    "field": "result_model",
                    "type": "result_model_error",
                    "message": str(exc),
                }
            ],
        )
        logger.warning("Tool %s result validation error: %s", tool_name, invalid.error)
        await run_hooks(
            "post_tool_use",
            {
                "conversation_id": conv_id,
                "tool_input": tool_input,
                "is_error": True,
                "error": invalid.error,
            },
            tool_name=tool_name,
        )
        return invalid

    result.output = validated.model_dump(mode="json")
    await run_hooks(
        "post_tool_use",
        {
            "conversation_id": conv_id,
            "tool_input": tool_input,
            "is_error": False,
        },
        tool_name=tool_name,
    )
    return result


async def execute_tool_batch(
    calls: list[dict[str, Any]],
    ctx: ToolContext,
    *,
    concurrency: int = DEFAULT_CONCURRENCY,
    on_complete: Callable[[int, ToolResult, int], None] | None = None,
) -> list[ToolResult]:
    """Execute a batch of tool calls concurrently with a semaphore.

    Args:
        calls: List of ``{"tool": Tool, "input": dict, "tool_use_id": str}``.
        ctx: Shared tool context.
        concurrency: Max concurrent executions.
        on_complete: Optional callback ``(idx, result, elapsed_ms)`` invoked as
            soon as each individual tool finishes.

    Returns:
        List of ToolResult in the same order as *calls*.
    """
    if not calls:
        return []

    sem = asyncio.Semaphore(concurrency)

    async def _run(idx: int, call: dict) -> ToolResult:
        async with sem:
            t0 = time.monotonic()
            result = await execute_tool(call["tool"], call["input"], ctx)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
        if on_complete is not None:
            on_complete(idx, result, elapsed_ms)
        return result

    return list(await asyncio.gather(*(_run(i, c) for i, c in enumerate(calls))))

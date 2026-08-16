"""Parallel tool executor for the agent harness (F-H1).

Groups read-only calls and runs them via asyncio.gather with a
semaphore-based concurrency limit. Results are returned in the
same order as the input calls.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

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


def _estimate_tokens(output: Any) -> int:
    serialized = json.dumps(output, separators=(",", ":"), default=str)
    return max(1, (len(serialized) + 3) // 4)


async def execute_tool(tool: Tool, tool_input: dict, ctx: ToolContext) -> ToolResult:
    tool_name = getattr(tool, "name", "unknown")
    try:
        result = await tool.handler(tool_input, ctx)
    except Exception as exc:
        logger.warning("Tool %s failed: %s", tool_name, exc)
        return ToolResult(error=str(exc), error_code="tool_execution_error")

    if not isinstance(result, ToolResult):
        return _invalid_result(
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

    if result.is_error:
        return result

    result_model = getattr(tool, "result_model", UntypedToolResult)
    try:
        validated = result_model.model_validate(result.output, strict=True)
    except ValidationError as exc:
        details = _validation_details(exc)
        return _invalid_result(tool, "Result schema validation failed.", details)
    except (TypeError, ValueError) as exc:
        return _invalid_result(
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

    result.output = validated.model_dump(mode="json")
    token_count = _estimate_tokens(result.output)
    max_result_tokens = getattr(tool, "max_result_tokens", 4000)
    if token_count > max_result_tokens:
        return ToolResult(
            error=(
                f"Tool '{tool_name}' result is too large: approximately "
                f"{token_count} tokens exceeds max_result_tokens="
                f"{max_result_tokens}. Return a smaller result."
            ),
            error_code="tool_result_too_large",
            error_details=[
                {
                    "field": "output",
                    "type": "max_result_tokens",
                    "message": (
                        f"approximately {token_count} tokens exceeds "
                        f"{max_result_tokens}"
                    ),
                }
            ],
        )
    return result


async def execute_tool_batch(
    calls: list[dict[str, Any]],
    ctx: ToolContext,
    *,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> list[ToolResult]:
    """Execute a batch of tool calls concurrently with a semaphore.

    Args:
        calls: List of ``{"tool": Tool, "input": dict, "tool_use_id": str}``.
        ctx: Shared tool context.
        concurrency: Max concurrent executions.

    Returns:
        List of ToolResult in the same order as *calls*.
    """
    if not calls:
        return []

    sem = asyncio.Semaphore(concurrency)

    async def _run(call: dict) -> ToolResult:
        async with sem:
            return await execute_tool(call["tool"], call["input"], ctx)

    return list(await asyncio.gather(*(_run(c) for c in calls)))

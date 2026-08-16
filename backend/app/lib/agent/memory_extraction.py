"""Typed validation of memory-extraction LLM output (#236).

Two non-streamed LiteLLM paths extract memory at end of turn:

* long-term facts -- ``harness.extract_memory_facts``
* session summary  -- ``session_memory.extract_session_summary``

Both used to assume a populated text choice and then trust unconstrained JSON.
This module is the trust boundary: it turns a LiteLLM ``ModelResponse`` into a
typed :class:`MemoryExtractionResult`, rejecting empty choices, missing /
non-string content, non-success finish reasons, wrong top-level JSON types,
invalid enum values, empty content, and unreasonable sizes/counts.

The six outcomes are mutually exclusive and distinguish a *failure* from an
intentional schema-valid empty result:

``success``         valid schema, at least one fact / a real summary
``no-facts``        valid schema, intentionally empty (``[]`` or ``{}``)
``incomplete``      finish reason signals truncation / filtering
``malformed``       content present + clean finish, but unparseable or wrong shape
``schema-invalid``  valid JSON + correct top-level shape, but field validation fails
``provider-error``  the call raised, or no choice was returned at all

Telemetry records the outcome plus usage/cost, never the memory content. The
``reason`` field carries short category codes only.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import ValidationError

from app.lib.agent.memory_schemas import (
    ExtractedFact,
    LongTermFactExtraction,
    SessionSummaryExtraction,
)

logger = logging.getLogger(__name__)

# Only a clean completion may be trusted. Mirrors the main stream loop's
# ``_CLEAN_FINISH_REASONS`` (harness.py) so memory extraction applies the same
# response-boundary rule as the primary turn (#230).
_SUCCESS_FINISH_REASONS = frozenset({"stop"})


class MemoryExtractionOutcome(str, Enum):
    SUCCESS = "success"
    NO_FACTS = "no-facts"
    INCOMPLETE = "incomplete"
    MALFORMED = "malformed"
    SCHEMA_INVALID = "schema-invalid"
    PROVIDER_ERROR = "provider-error"


class MemoryExtractionKind(str, Enum):
    LONG_TERM_FACTS = "long_term_facts"
    SESSION_SUMMARY = "session_summary"


@dataclass
class MemoryExtractionResult:
    """Typed outcome of one memory-extraction call.

    ``facts`` is populated only for a successful long-term-fact extraction;
    ``summary`` only for a successful session-summary extraction. ``usage`` is
    filled whenever the provider returned token counts (even on failure, so
    telemetry can record the cost of a failed attempt).
    """

    outcome: MemoryExtractionOutcome
    kind: MemoryExtractionKind
    facts: list[ExtractedFact] = field(default_factory=list)
    summary: SessionSummaryExtraction | None = None
    usage: dict[str, Any] | None = None
    reason: str | None = None

    @property
    def is_success(self) -> bool:
        return self.outcome is MemoryExtractionOutcome.SUCCESS

    @property
    def is_failure(self) -> bool:
        return self.outcome in {
            MemoryExtractionOutcome.INCOMPLETE,
            MemoryExtractionOutcome.MALFORMED,
            MemoryExtractionOutcome.SCHEMA_INVALID,
            MemoryExtractionOutcome.PROVIDER_ERROR,
        }


# ---------------------------------------------------------------------------
# Response-shape helpers
# ---------------------------------------------------------------------------


def _extract_usage(response: Any) -> dict[str, Any] | None:
    """Pull token counts and cost off a LiteLLM ``ModelResponse``.

    Returns ``None`` when no usage block is present. Cost prefers LiteLLM's
    cache-aware ``response_cost``; the caller may enrich a ``None`` cost via
    ``litellm.cost_per_token``. Never raises.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    input_tokens = getattr(usage, "prompt_tokens", None)
    output_tokens = getattr(usage, "completion_tokens", None)
    cost: float | None = None
    hidden = getattr(response, "_hidden_params", None)
    if isinstance(hidden, dict):
        raw_cost = hidden.get("response_cost")
        if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool):
            cost = float(raw_cost)
    return {
        "input_tokens": int(input_tokens) if input_tokens is not None else None,
        "output_tokens": int(output_tokens) if output_tokens is not None else None,
        "cost_usd": cost,
    }


def _first_choice(response: Any) -> tuple[Any | None, str | None]:
    """Return ``(choice, reason)`` where ``reason`` explains why no choice."""
    choices = getattr(response, "choices", None)
    if not choices:
        return None, "empty_choices"
    try:
        return choices[0], None
    except (IndexError, TypeError):
        return None, "empty_choices"


def _strip_json_fences(text: str) -> str:
    """Remove a single wrapping ```json ... ``` (or ``` ... ```) fence.

    Providers occasionally wrap JSON in markdown fences even when asked for raw
    JSON. Only the outermost fence is stripped so nested fenced strings inside
    a fact are preserved.
    """
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    # Drop the opening fence line (``` or ```json).
    first_newline = stripped.find("\n")
    if first_newline == -1:
        return stripped
    inner = stripped[first_newline + 1 :]
    if inner.endswith("```"):
        inner = inner[:-3]
    return inner.strip()


def _parse_json(text: str) -> tuple[Any | None, str | None]:
    """Parse JSON tolerantly. Returns ``(value, None)`` or ``(None, reason)``."""
    try:
        return json.loads(text), None
    except json.JSONDecodeError:
        return None, "invalid_json"


def _schema_invalid_reason(err: ValidationError) -> str:
    """Build a content-free reason from a Pydantic ValidationError.

    Uses only the error ``type`` codes (e.g. ``enum``, ``string_too_long``,
    ``too_many_items``) and the field ``loc`` — never the input values, which
    could contain sensitive memory content.
    """
    parts = []
    for e in err.errors():
        loc = ".".join(str(p) for p in e.get("loc", []) if p != "")
        etype = e.get("type", "value_error")
        parts.append(f"{loc}:{etype}" if loc else etype)
    return ",".join(sorted(set(parts))) or "schema_invalid"


def _content_text(choice: Any) -> tuple[str | None, str | None]:
    """Return ``(text, reason)`` for the choice's message content."""
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None) if message is not None else None
    if not isinstance(content, str):
        return None, "content_not_string"
    if not content.strip():
        return None, "content_empty"
    return content, None


# ---------------------------------------------------------------------------
# Public validators
# ---------------------------------------------------------------------------


def validate_long_term_facts(response: Any) -> MemoryExtractionResult:
    """Validate a non-streamed LLM response into long-term facts.

    Expected top-level JSON shape: an object ``{"facts": [...]}`` where each
    item has ``fact_type`` and ``content``. The extraction prompt tells the
    model to return ``{"facts": []}`` (or ``{}``) when nothing is worth
    remembering; that is a valid ``no-facts`` outcome, distinct from failure.
    A top-level list or scalar is rejected as ``malformed``.
    """
    usage = _extract_usage(response)

    choice, reason = _first_choice(response)
    if choice is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=reason,
        )

    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason not in _SUCCESS_FINISH_REASONS:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.INCOMPLETE,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=f"finish_reason={finish_reason}",
        )

    text, content_reason = _content_text(choice)
    if text is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=content_reason,
        )

    value, parse_reason = _parse_json(_strip_json_fences(text))
    if value is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=parse_reason,
        )
    if not isinstance(value, dict):
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=f"wrong_top_level_type:{type(value).__name__}",
        )

    # The intentional "nothing worth remembering" markers are ``{}`` (no
    # ``facts`` key) and ``{"facts": []}`` (empty list). Both are valid empty
    # results, not failures.
    if "facts" not in value:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.NO_FACTS,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            facts=[],
            usage=usage,
        )

    try:
        extracted = LongTermFactExtraction.model_validate(value)
    except ValidationError as err:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.SCHEMA_INVALID,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            usage=usage,
            reason=_schema_invalid_reason(err),
        )

    if not extracted.facts:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.NO_FACTS,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
            facts=[],
            usage=usage,
        )

    return MemoryExtractionResult(
        outcome=MemoryExtractionOutcome.SUCCESS,
        kind=MemoryExtractionKind.LONG_TERM_FACTS,
        facts=extracted.facts,
        usage=usage,
    )


def validate_session_summary(response: Any) -> MemoryExtractionResult:
    """Validate a non-streamed LLM response into a session summary.

    Expected top-level JSON shape: an object ``{"summary", "key_facts"}``. The
    extraction prompt tells the model to return ``{}`` when nothing is worth
    remembering; that (and any dict without a ``summary`` key) is treated as a
    valid ``no-facts`` outcome, distinct from any failure.
    """
    usage = _extract_usage(response)

    choice, reason = _first_choice(response)
    if choice is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=reason,
        )

    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason not in _SUCCESS_FINISH_REASONS:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.INCOMPLETE,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=f"finish_reason={finish_reason}",
        )

    text, content_reason = _content_text(choice)
    if text is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=content_reason,
        )

    value, parse_reason = _parse_json(_strip_json_fences(text))
    if value is None:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=parse_reason,
        )
    if not isinstance(value, dict):
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=f"wrong_top_level_type:{type(value).__name__}",
        )

    # The prompt's intentional "nothing worth remembering" marker is ``{}`` —
    # any dict without a ``summary`` key is treated as a valid empty result,
    # not a failure.
    if "summary" not in value:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.NO_FACTS,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            summary=None,
            usage=usage,
        )

    try:
        summary = SessionSummaryExtraction.model_validate(value)
    except ValidationError as err:
        return MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.SCHEMA_INVALID,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            usage=usage,
            reason=_schema_invalid_reason(err),
        )

    return MemoryExtractionResult(
        outcome=MemoryExtractionOutcome.SUCCESS,
        kind=MemoryExtractionKind.SESSION_SUMMARY,
        summary=summary,
        usage=usage,
    )


# ---------------------------------------------------------------------------
# Telemetry + cost helpers (used by the two call sites)
# ---------------------------------------------------------------------------


def fill_cost_fallback(
    result: MemoryExtractionResult,
    *,
    cost_per_token_fn: Any,
    model: str,
) -> None:
    """Fill ``result.usage["cost_usd"]`` when the provider omitted a cost.

    LiteLLM usually attaches ``response_cost`` on the response; when it does
    not, compute one from the token counts via the injected callable (callers
    pass ``litellm.cost_per_token``). Mutates ``result.usage`` in place and
    never raises — cost is best-effort telemetry, not a correctness concern.
    """
    usage = result.usage
    if usage is None or usage.get("cost_usd") is not None:
        return
    in_tok = usage.get("input_tokens") or 0
    out_tok = usage.get("output_tokens") or 0
    if not (in_tok or out_tok):
        return
    try:
        prompt_cost, completion_cost = cost_per_token_fn(
            model=model,
            prompt_tokens=in_tok,
            completion_tokens=out_tok,
        )
        usage["cost_usd"] = float((prompt_cost or 0.0) + (completion_cost or 0.0))
    except Exception:
        pass


def record_memory_telemetry(
    turn_log: Any | None,
    conversation_id: int | None,
    result: MemoryExtractionResult,
    *,
    duration_ms: int,
) -> None:
    """Record one ``memory_extraction`` event on turn telemetry (best-effort).

    If ``turn_log`` is supplied, log there. Otherwise, when a
    ``conversation_id`` is available, open a short-lived ``TurnLogger`` scoped
    to that conversation so the auxiliary call's usage/cost is still attached
    to the conversation's telemetry file. Never raises and never logs memory
    content — only outcome, usage, cost, and a content-free reason code.
    """
    if turn_log is not None:
        logger_obj = turn_log
    elif conversation_id is not None:
        try:
            from app.lib.agent.turn_logger import TurnLogger

            logger_obj = TurnLogger(conversation_id)
        except Exception:
            logger_obj = None
    else:
        logger_obj = None

    if logger_obj is None:
        return

    usage = result.usage or {}
    try:
        logger_obj.log_memory_extraction(
            result.kind.value,
            result.outcome.value,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            cost_usd=usage.get("cost_usd"),
            duration_ms=duration_ms,
            reason=result.reason,
        )
    except Exception:
        pass

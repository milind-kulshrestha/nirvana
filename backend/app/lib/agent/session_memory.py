"""Session memory extraction and persistence (F-M4).

At the end of each turn, Haiku extracts a compact summary of what happened
and what the user cares about. This summary is stored on the Conversation
and injected into the session_layer on subsequent turns.

Extraction is a typed, observable best-effort operation (#236): the LLM
response is validated by ``app.lib.agent.memory_extraction`` and only a
``success`` outcome with a schema-valid summary is returned for persistence.
``no-facts`` is an intentional empty result; every other outcome is a
non-fatal failure. The call never raises.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import litellm

from app.lib.agent.circuit_breaker import CircuitBreaker
from app.lib.agent.llm_retry import nonstream_completion_with_retry
from app.lib.agent.memory_extraction import (
    MemoryExtractionKind,
    MemoryExtractionOutcome,
    MemoryExtractionResult,
    fill_cost_fallback,
    record_memory_telemetry,
    validate_session_summary,
)

from app.lib.agent.models import MEMORY_EXTRACTION_MODEL, cost_per_token
from app.lib.agent.turn_logger import TurnLogger

logger = logging.getLogger(__name__)

_EXTRACTION_PROMPT = """\
Update the running session summary for this investment research conversation.
If a prior summary is provided, fold this turn's new progress into a tight 1-3 sentence rolling summary (do not lose important earlier thread context).
Extract:
1. "summary": 1-3 sentence rolling summary of the thread so far, including key conclusions.
2. "key_facts": concise, reusable facts learned in this turn (key numbers with dates/sources, tickers/comparisons analyzed, user constraints or goals expressed in this thread).

Return JSON: {"summary": "...", "key_facts": ["...", "..."]}
Only include genuinely useful facts. Return {} if nothing worth remembering."""


async def extract_session_summary(
    *,
    tool_results: str,
    query: str,
    assistant_response: str | None = None,
    prior_summary: str | None = None,
    api_key: str | None = None,
    turn_log: "TurnLogger | None" = None,
    conversation_id: int | None = None,
    breaker: CircuitBreaker | None = None,
) -> MemoryExtractionResult:
    """Extract a session summary from the current turn using Haiku.

    Returns a typed :class:`MemoryExtractionResult`. A ``success`` outcome
    carries a :class:`SessionSummaryExtraction` on ``.summary``; ``no-facts``
    means the model intentionally returned nothing; every other outcome is a
    non-fatal failure. Never raises — extraction must not break the turn.
    """
    try:
        from app.lib.agent.harness import _api_base_kwargs, _get_api_key_for_model

        key = api_key or _get_api_key_for_model(MEMORY_EXTRACTION_MODEL)
        base_kwargs = _api_base_kwargs(MEMORY_EXTRACTION_MODEL)
    except Exception:  # config resolution must never break the turn
        key, base_kwargs = None, {}

    if not key:
        result = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            reason="no_api_key",
        )
        record_memory_telemetry(turn_log, conversation_id, result, duration_ms=0)
        return result

    user_parts = []
    if prior_summary:
        user_parts.append(f"Prior session summary:\n{prior_summary[:800]}")
    user_parts.append(f"User query: {query}")
    if tool_results and tool_results.strip():
        user_parts.append(f"Tool results:\n{tool_results[:2500]}")
    if assistant_response and assistant_response.strip():
        user_parts.append(f"Assistant conclusion:\n{assistant_response[:1500]}")
    user_payload = "\n\n".join(user_parts)

    start = time.monotonic()
    try:
        response = await nonstream_completion_with_retry(
            litellm.acompletion,
            {
                "model": MEMORY_EXTRACTION_MODEL,
                "max_tokens": 300,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": _EXTRACTION_PROMPT},
                    {
                        "role": "user",
                        "content": user_payload,
                    },
                ],
                "api_key": key,
                "stream": False,
                **base_kwargs,
            },
            logger=logger,
            operation="session-memory",
            breaker=breaker,
            turn_log=turn_log,
            timeout_seconds=min(
                __import__("app.config", fromlist=["settings"]).settings.LLM_OVERALL_TIMEOUT_SECONDS,
                30.0,
            ),
        )
        result = validate_session_summary(response)
        fill_cost_fallback(
            result,
            cost_per_token_fn=cost_per_token,
            model=MEMORY_EXTRACTION_MODEL,
        )
    except Exception as e:  # non-fatal: never break the turn
        logger.debug("Session memory extraction call failed: %s", e)
        result = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.PROVIDER_ERROR,
            kind=MemoryExtractionKind.SESSION_SUMMARY,
            reason="exception",
        )

    record_memory_telemetry(
        turn_log,
        conversation_id,
        result,
        duration_ms=int((time.monotonic() - start) * 1000),
    )
    return result


def update_session_memory(
    db,
    *,
    conversation_id: int,
    summary: dict,
) -> None:
    """Persist a session summary to the Conversation model.

    Merges key_facts with any existing facts (deduped).
    """
    from app.models.conversation import Conversation

    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        return

    existing = dict(conv.session_memory or {})
    # Preserve deterministic order (newest facts kept, case-insensitive dedup)
    # and cap stored key_facts so DB rows stay bounded and prompt slices keep
    # the freshest facts.
    seen_norm: set[str] = set()
    ordered_facts: list[str] = []
    for fact in list(existing.get("key_facts", [])) + list(summary.get("key_facts", [])):
        text = str(fact).strip()
        if not text:
            continue
        key = text.lower()
        if key in seen_norm:
            continue
        seen_norm.add(key)
        ordered_facts.append(text)
    merged_facts = ordered_facts[-30:]

    # Preserve extra keys (e.g. verifier_feedback written moments earlier).
    existing.update(
        {
            "summary": summary.get("summary", existing.get("summary", "")),
            "key_facts": merged_facts,
            "updated_at": summary.get(
                "updated_at", datetime.now(timezone.utc).isoformat()
            ),
        }
    )
    conv.session_memory = existing
    db.commit()

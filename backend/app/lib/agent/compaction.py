"""Context compaction strategies (F-M2).

Tier 1: Clear oldest tool results from scratchpad (existing behavior).
Tier 2: Aggressive clear — keep only 2 most recent tool results.

These are invoked by the harness when token estimates exceed the budget.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_AGGRESSIVE_KEEP = 2


def should_compact(*, token_count: int, threshold: int) -> bool:
    """Return True if context compaction should fire."""
    return token_count > threshold


def compact_context(
    *,
    scratchpad,
    token_count: int,
    threshold: int,
    keep_tool_uses: int = 5,
    recheck_tokens=None,
) -> dict:
    """Run tiered compaction on the scratchpad.

    Returns a dict describing what happened:
    ``{"tier": int, "cleared": int, "kept": int}``.
    When ``recheck_tokens`` is provided and Tier 1 still leaves the context
    over ``threshold``, escalates directly to Tier 2 in the same pass.
    """
    # Tier 1: standard clear
    cleared_t1 = scratchpad.clear_oldest_tool_results(keep_tool_uses)
    if cleared_t1 > 0:
        if recheck_tokens is None or not should_compact(
            token_count=recheck_tokens(), threshold=threshold
        ):
            logger.debug("Tier-1 compaction: cleared %d tool results", cleared_t1)
            return {"tier": 1, "cleared": cleared_t1, "kept": keep_tool_uses}
        # Still over threshold after Tier 1 — escalate to Tier 2 immediately.
        cleared_t2 = scratchpad.clear_oldest_tool_results(_AGGRESSIVE_KEEP)
        total_cleared = cleared_t1 + cleared_t2
        logger.debug(
            "Tier-2 compaction (escalated): cleared %d tool results, kept %d",
            total_cleared,
            _AGGRESSIVE_KEEP,
        )
        return {"tier": 2, "cleared": total_cleared, "kept": _AGGRESSIVE_KEEP}

    # Tier 2: aggressive — keep only 2
    cleared = scratchpad.clear_oldest_tool_results(_AGGRESSIVE_KEEP)
    logger.debug("Tier-2 compaction: aggressive clear, kept %d", _AGGRESSIVE_KEEP)
    return {"tier": 2, "cleared": cleared, "kept": _AGGRESSIVE_KEEP}

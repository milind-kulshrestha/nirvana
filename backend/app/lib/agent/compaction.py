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
) -> dict:
    """Run tiered compaction on the scratchpad.

    Returns a dict describing what happened: {"tier": int, "cleared": int}.
    """
    # Tier 1: standard clear
    cleared = scratchpad.clear_oldest_tool_results(keep_tool_uses)
    if cleared > 0:
        logger.debug("Tier-1 compaction: cleared %d tool results", cleared)
        return {"tier": 1, "cleared": cleared}

    # Tier 2: aggressive — keep only 2
    cleared = scratchpad.clear_oldest_tool_results(_AGGRESSIVE_KEEP)
    logger.debug("Tier-2 compaction: aggressive clear, kept %d", _AGGRESSIVE_KEEP)
    return {"tier": 2, "cleared": cleared}

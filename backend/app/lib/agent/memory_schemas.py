"""Explicit Pydantic schemas for memory-extraction LLM output (#236).

These are the trust boundary for the two non-streamed memory-extraction paths
(long-term facts in ``harness.extract_memory_facts`` and the session summary in
``session_memory.extract_session_summary``). LiteLLM structured-output is a
hint; these schemas are what actually decides what may be persisted.

Sizes are bounded so a misbehaving provider cannot flood memory with huge or
endless fields. Limits are intentionally generous for genuinely useful facts.
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, Field

# A user-stated preference (asset preference, UI habit, etc.).
FACT_TYPE_PREFERENCE = "preference"
# A holding / position the user disclosed.
FACT_TYPE_PORTFOLIO = "portfolio"
# A recurring approach the user takes to research or investing.
FACT_TYPE_STRATEGY = "strategy"
# A stated tolerance for risk.
FACT_TYPE_RISK_TOLERANCE = "risk_tolerance"


class FactType(str, Enum):
    """Allowed values for ``ExtractedFact.fact_type``.

    Inherits ``str`` so ``.value`` is JSON-serializable and the enum serializes
    cleanly into a DB ``String`` column.
    """

    PREFERENCE = FACT_TYPE_PREFERENCE
    PORTFOLIO = FACT_TYPE_PORTFOLIO
    STRATEGY = FACT_TYPE_STRATEGY
    RISK_TOLERANCE = FACT_TYPE_RISK_TOLERANCE


# Size guards — reject unreasonable provider output before it reaches the DB.
MAX_FACTS = 50
MAX_FACT_CONTENT_LENGTH = 2000
MAX_KEY_FACTS = 50
MAX_KEY_FACT_LENGTH = 500
MAX_SUMMARY_LENGTH = 1000


class ExtractedFact(BaseModel):
    """One long-term fact extracted from a conversation."""

    fact_type: FactType
    content: str = Field(min_length=1, max_length=MAX_FACT_CONTENT_LENGTH)


class LongTermFactExtraction(BaseModel):
    """Top-level schema for the long-term-fact extraction call.

    The model is asked to return a JSON array; this wrapper carries the parsed
    list so the validator can apply list-level size limits in one place.
    """

    facts: list[ExtractedFact] = Field(max_length=MAX_FACTS)


# Each key fact must be a non-empty string within the length bound. Declared as
# an Annotated alias so the per-item constraint is enforced on validation, not
# just on the list length.
KeyFact = Annotated[str, Field(min_length=1, max_length=MAX_KEY_FACT_LENGTH)]


class SessionSummaryExtraction(BaseModel):
    """Top-level schema for the session-summary extraction call."""

    summary: str = Field(min_length=1, max_length=MAX_SUMMARY_LENGTH)
    key_facts: list[KeyFact] = Field(
        default_factory=list,
        max_length=MAX_KEY_FACTS,
    )

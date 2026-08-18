"""Structured numeric claims schema (#261, part of #201 H1 guardrails floor).

Outgoing numeric answers must be STRUCTURED and TRACEABLE: every surfaced figure
carries a NumericClaim whose ``source`` resolves to the originating session
tool-call id (never model recall). A figure with no backing session tool call
serializes with ``source: null`` — a fabricated id is never invented here.

No verification logic lives in this issue (#256 consumes these claims); these
tests only pin the schema, the envelope-derived provenance, and the
``{prose, claims}`` canvas-artifact serialization.
"""

import pytest
from pydantic import ValidationError

from app.lib.agent.numeric_claims import (
    NumericArtifact,
    NumericClaim,
    claim_from_tool_result,
    recalled_claim,
)


def _envelope(as_of="2026-08-17T12:00:00+00:00", source="yfinance"):
    """A minimal market envelope as tools receive it from market_data.*."""
    return {
        "data": {"price": 431.25},
        "meta": {
            "symbol": "SPY",
            "as_of": as_of,
            "source": source,
            "ttl_seconds": 900,
            "is_stale": False,
        },
    }


# ── NumericClaim model ────────────────────────────────────────────────────


def test_numeric_claim_fields_validated():
    claim = NumericClaim(
        value=431.25,
        unit="USD",
        as_of="2026-08-17T12:00:00+00:00",
        source="toolu_abc123",
    )
    assert claim.value == 431.25
    assert claim.unit == "USD"
    assert claim.as_of == "2026-08-17T12:00:00+00:00"
    assert claim.source == "toolu_abc123"


def test_numeric_claim_rejects_extra_fields():
    with pytest.raises(ValidationError):
        NumericClaim(
            value=1.0,
            unit="USD",
            as_of="2026-08-17T12:00:00+00:00",
            source="toolu_abc123",
            provenance="model_recall",  # not a real field — reject
        )


def test_numeric_claim_source_may_be_null():
    claim = NumericClaim(value=1.0, unit="%", as_of=None, source=None)
    assert claim.source is None
    assert claim.as_of is None


def test_numeric_claim_value_must_be_numeric():
    with pytest.raises(ValidationError):
        NumericClaim(value="lots", unit="USD", as_of=None, source="toolu_x")


# ── claim_from_tool_result: envelope-derived provenance ───────────────────


def test_claim_from_tool_result_uses_envelope_as_of_and_tool_call_id():
    env = _envelope(as_of="2026-08-17T09:30:00+00:00")
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=env
    )
    # source is the ORIGINATING tool-call id, never the provider name.
    assert claim.source == "toolu_price1"
    # as_of comes from the result envelope, not the wall clock or model recall.
    assert claim.as_of == "2026-08-17T09:30:00+00:00"
    assert claim.value == 431.25
    assert claim.unit == "USD"


def test_claim_from_tool_result_tolerates_envelope_without_meta():
    # A tool result that isn't a market envelope still yields a claim traceable
    # to its tool call — just with no as_of to inherit.
    claim = claim_from_tool_result(
        value=7, unit="count", tool_use_id="toolu_scan", envelope={"data": []}
    )
    assert claim.source == "toolu_scan"
    assert claim.as_of is None


# ── recalled figures serialize with source: null ──────────────────────────


def test_recalled_claim_has_null_source_not_fabricated_id():
    claim = recalled_claim(value=3.14, unit="ratio")
    assert claim.source is None
    assert claim.as_of is None
    assert claim.model_dump()["source"] is None


# ── canvas artifact: {prose, claims: [NumericClaim]} ──────────────────────


def test_numeric_artifact_serializes_prose_and_claims():
    env = _envelope()
    backed = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=env
    )
    recalled = recalled_claim(value=3.14, unit="ratio")
    artifact = NumericArtifact(
        prose="SPY trades at $431.25; its long-run ratio is ~3.14.",
        claims=[backed, recalled],
    )
    dumped = artifact.model_dump()
    assert dumped["prose"].startswith("SPY trades")
    assert len(dumped["claims"]) == 2
    assert dumped["claims"][0]["source"] == "toolu_price1"
    assert dumped["claims"][1]["source"] is None


def test_artifact_claim_source_resolves_to_a_session_tool_call():
    # Simulate a session: a tool call produced a result the answer draws from.
    session_tool_calls = {
        "toolu_price1": _envelope(as_of="2026-08-17T09:30:00+00:00"),
    }
    tool_use_id = "toolu_price1"
    claim = claim_from_tool_result(
        value=431.25,
        unit="USD",
        tool_use_id=tool_use_id,
        envelope=session_tool_calls[tool_use_id],
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])
    # The surfaced figure's source resolves back to a real session tool call.
    assert artifact.claims[0].source in session_tool_calls
    assert artifact.claims[0].as_of == "2026-08-17T09:30:00+00:00"


def test_empty_claims_list_is_valid():
    artifact = NumericArtifact(prose="No numbers here.", claims=[])
    assert artifact.claims == []

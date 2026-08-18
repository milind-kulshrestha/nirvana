"""Structured numeric claims for outgoing answers (#261, part of #201).

A numeric answer's figures must be STRUCTURED and TRACEABLE so #256 can later
verify them without regexing prose. Each figure becomes a ``NumericClaim`` whose
``source`` is the originating session tool-call id — never model recall, never a
fabricated id. ``as_of`` is inherited from the tool result's envelope. A figure
the model recalled with no backing session tool call gets ``source: null``.

Numeric canvas artifacts serialize as ``{prose, claims: [NumericClaim]}`` so
every surfaced figure traces to the envelope it came from.

No verification logic lives here — #256 consumes these claims.
"""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict

from app.lib.agent.result_models import StrictResultModel


class NumericClaim(StrictResultModel):
    """One numeric figure surfaced in an answer, with its provenance.

    ``source`` is the originating session tool-call id (the harness'
    ``tool_use_id``) or ``None`` for a model-recalled figure with no backing
    session tool call. ``as_of`` is copied from the tool result's envelope
    ``meta.as_of`` — the provider timestamp, not the wall clock — or ``None``
    when the result carried no envelope.
    """

    model_config = ConfigDict(extra="forbid")

    value: float
    unit: str
    as_of: str | None = None
    source: str | None = None


class NumericArtifact(StrictResultModel):
    """A numeric canvas artifact: prose plus the claims backing its figures."""

    prose: str
    claims: list[NumericClaim]


def claim_from_tool_result(
    *,
    value: float,
    unit: str,
    tool_use_id: str,
    envelope: Any,
) -> NumericClaim:
    """Build a claim for a figure drawn from a session tool-call result.

    ``source`` is the tool-call id (``tool_use_id``); ``as_of`` is inherited from
    the envelope's ``meta.as_of`` when present. A non-envelope result (no
    ``meta``) yields a claim still traceable to its tool call, with no ``as_of``.
    """
    as_of = None
    if isinstance(envelope, dict):
        meta = envelope.get("meta")
        if isinstance(meta, dict):
            as_of = meta.get("as_of")
    return NumericClaim(value=value, unit=unit, as_of=as_of, source=tool_use_id)


def recalled_claim(*, value: float, unit: str) -> NumericClaim:
    """Build a claim for a model-recalled figure with no backing tool call.

    ``source`` is ``None`` (never a fabricated id); #256 blocks on it later.
    """
    return NumericClaim(value=value, unit=unit, as_of=None, source=None)

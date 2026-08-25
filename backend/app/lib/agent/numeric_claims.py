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

import re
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


# Figure patterns → (regex, unit). Anchored on the marker ($, %, x) so a bare
# integer year or count is never picked up as a figure. Each carries source=None
# so the verifier's provenance check flags it against the session tool calls.
_FIGURE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\$(\d+(?:\.\d+)?)"), "usd"),
    (re.compile(r"(\d+(?:\.\d+)?)%"), "percent"),
    (re.compile(r"(\d+(?:\.\d+)?)x\b"), "ratio"),
]

# Non-figure numeric contexts to drop: fiscal-year labels, version strings, page
# references. Matched over the raw text; any span they cover is masked out before
# figure scanning so e.g. ``FY2024`` never yields a 2024 figure.
_MASKS: list[re.Pattern[str]] = [
    re.compile(r"\bFY\s*\d{4}\b", re.IGNORECASE),
    re.compile(r"\bv\d+(?:\.\d+)+\b", re.IGNORECASE),
    re.compile(r"\bpage\s+\d+\b", re.IGNORECASE),
]


def _extract_numeric_artifact(text: str) -> NumericArtifact:
    """Regex-scan answer prose into a :class:`NumericArtifact` (#277).

    Conservative: only marked figures ($, %, x) become claims — a bare integer
    (year, page, count) is left alone. Version/fiscal/page contexts are masked
    first so their digits never surface. Every claim gets ``source=None`` so the
    verifier's provenance check reconciles it against the session tool calls.
    """
    masked = text
    for mask in _MASKS:
        masked = mask.sub(lambda m: " " * len(m.group(0)), masked)

    claims: list[NumericClaim] = []
    for pattern, unit in _FIGURE_PATTERNS:
        for m in pattern.finditer(masked):
            claims.append(recalled_claim(value=float(m.group(1)), unit=unit))

    return NumericArtifact(prose=text, claims=claims)

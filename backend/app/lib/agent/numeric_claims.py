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
    raw: str | None = None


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
    raw: str | None = None,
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
    return NumericClaim(
        value=value, unit=unit, as_of=as_of, source=tool_use_id, raw=raw
    )


def recalled_claim(
    *, value: float, unit: str, raw: str | None = None
) -> NumericClaim:
    """Build a claim for a model-recalled figure with no backing tool call.

    ``source`` is ``None`` (never a fabricated id); #256 blocks on it later.
    """
    return NumericClaim(value=value, unit=unit, as_of=None, source=None, raw=raw)


# Figure patterns → (regex, unit). Anchored on the marker ($, %, x) so a bare
# integer year or count is never picked up as a figure. Optional magnitude
# suffix (K/M/B/T) on dollar figures lets "$1.5B" reconcile against 1_500_000_000.
_FIGURE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\$(\d+(?:,\d{3})*(?:\.\d+)?)\s*([KMBT])?\b", re.IGNORECASE), "usd"),
    (re.compile(r"(\d+(?:\.\d+)?)%"), "percent"),
    (re.compile(r"(\d+(?:\.\d+)?)x\b"), "ratio"),
]

_SUFFIX_SCALE = {
    "k": 1e3,
    "m": 1e6,
    "b": 1e9,
    "t": 1e12,
}

# Non-figure numeric contexts to drop: fiscal-year labels, version strings, page
# references. Matched over the raw text; any span they cover is masked out before
# figure scanning so e.g. ``FY2024`` never yields a 2024 figure.
_MASKS: list[re.Pattern[str]] = [
    re.compile(r"\bFY\s*\d{4}\b", re.IGNORECASE),
    re.compile(r"\bv\d+(?:\.\d+)+\b", re.IGNORECASE),
    re.compile(r"\bpage\s+\d+\b", re.IGNORECASE),
]


# Numeric literal scanner for verified computation outputs (execute_python stdout
# and inline text artifacts). Captures signed numbers with optional commas and
# K/M/B/T suffix so derived metrics printed by Python scripts are recognized as
# provenanced tool outputs without scraping arbitrary prose/error text.
_COMPUTE_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*([KMBTx%])?(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


def _collect_numbers_from_text(text: str, out: list[float]) -> None:
    for m in _COMPUTE_NUM_RE.finditer(text):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        out.append(val)
        suffix = (m.group(2) or "").lower()
        if suffix in _SUFFIX_SCALE:
            out.append(val * _SUFFIX_SCALE[suffix])


def _is_successful_compute_payload(obj: dict) -> bool:
    return (
        "stdout" in obj
        and "exit_code" in obj
        and obj.get("exit_code") == 0
        and not obj.get("timed_out")
    )


def _collect_numbers(obj: Any, out: list[float]) -> None:
    """Recursively gather numeric leaf values from a tool output/envelope."""
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, dict):
        if _is_successful_compute_payload(obj):
            stdout = obj.get("stdout")
            if isinstance(stdout, str) and stdout:
                _collect_numbers_from_text(stdout, out)
            for art in obj.get("artifacts") or ():
                if isinstance(art, dict):
                    content = art.get("content")
                    if isinstance(content, str) and content:
                        _collect_numbers_from_text(content, out)
        for k, v in obj.items():
            if k == "meta":
                continue
            _collect_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _collect_numbers(item, out)


def _match_tool_source(
    value: float,
    unit: str,
    scale: float,
    tool_numbers: dict[str, tuple[list[float], Any]],
) -> tuple[str, Any] | None:
    """Find a session tool call whose output backs *value* (within rounding tolerance)."""
    candidates = [value * scale]
    if scale != 1.0:
        # Also match raw unscaled numbers (e.g. a tool returning revenue_billions=1.5)
        candidates.append(value)
    if unit == "percent":
        # Tools often report percentages as decimals (0.152) or percentage points (15.2)
        candidates.append(value / 100.0)
        candidates.append(-value)
        candidates.append(-value / 100.0)
    elif unit == "usd":
        candidates.append(-value * scale)

    for tool_id, (nums, env) in tool_numbers.items():
        for raw in nums:
            for cand in candidates:
                tol = max(0.015, abs(cand) * 0.005)
                if abs(raw - cand) <= tol:
                    return tool_id, env
    return None


def _extract_numeric_artifact(
    text: str,
    session_tool_calls: dict[str, Any] | None = None,
) -> NumericArtifact:
    """Regex-scan answer prose into a :class:`NumericArtifact` (#277).

    Conservative: only marked figures ($, %, x) become claims — a bare integer
    (year, page, count) is left alone. Version/fiscal/page contexts are masked
    first so their digits never surface. When ``session_tool_calls`` is supplied,
    figures that match a number returned by a session tool call receive that
    tool call's provenance (``claim_from_tool_result``); unmatched figures stay
    ``source=None`` so the verifier flags genuinely recalled/ungrounded numbers.
    """
    masked = text
    for mask in _MASKS:
        masked = mask.sub(lambda m: " " * len(m.group(0)), masked)

    tool_numbers: dict[str, tuple[list[float], Any]] = {}
    if session_tool_calls:
        for tool_id, env in session_tool_calls.items():
            nums: list[float] = []
            _collect_numbers(env, nums)
            if nums:
                tool_numbers[tool_id] = (nums, env)

    claims: list[NumericClaim] = []
    for pattern, unit in _FIGURE_PATTERNS:
        for m in pattern.finditer(masked):
            raw_text = m.group(0)
            raw_num = m.group(1).replace(",", "")
            val = float(raw_num)
            suffix = m.group(2).lower() if m.lastindex and m.lastindex >= 2 and m.group(2) else ""
            scale = _SUFFIX_SCALE.get(suffix, 1.0)
            matched = (
                _match_tool_source(val, unit, scale, tool_numbers)
                if tool_numbers
                else None
            )
            if matched is not None:
                tool_id, env = matched
                claims.append(
                    claim_from_tool_result(
                        value=val,
                        unit=unit,
                        tool_use_id=tool_id,
                        envelope=env,
                        raw=raw_text,
                    )
                )
            else:
                claims.append(recalled_claim(value=val, unit=unit, raw=raw_text))

    return NumericArtifact(prose=text, claims=claims)

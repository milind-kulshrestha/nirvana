"""Blocking claims verifier for outgoing numeric answers (#256, part of #201).

Market envelopes expose freshness (``as_of``, ``ttl_seconds``, ``expires_at``),
but nothing reconciles the numbers an answer actually presents. A fluent answer
can carry a stale quote, a model-recalled figure, or a total that doesn't equal
the sum of its parts — delivered with full confidence. ``verify_analysis`` is a
deterministic check over the structured :class:`NumericClaim`s in an outgoing
:class:`NumericArtifact`, run BEFORE the artifact renders.

Checks, in order (a later check still runs so the log names every failure):

1. **Provenance completeness** — every figure's ``source`` resolves to a
   tool-call id present in the current session. Model recall (``source: null``)
   or a fabricated id is not provenance.
2. **Freshness** — each figure's ``as_of`` is re-judged against its envelope's
   TTL class *at verify time* (the envelope's frozen ``is_stale`` reflects when
   the tool ran, not now). Absolute ``expires_at`` (next quarterly filing) wins
   over ``ttl_seconds`` when set.
3. **Arithmetic** — declared component→total sums match (0.5% relative
   tolerance); declared weight groups sum to ~1.0 (±1%).
4. **Sanity bounds** — weights in [0, 1]; no negative share counts.

A failure blocks the unqualified artifact. A caller-supplied ``refetch``
triggers a bounded repair loop (refetch stale inputs, re-verify); unresolved
failures surface as an explicit ``disclosure``, never a silent warning. No new
market fetches happen here except through ``refetch``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.lib.agent.numeric_claims import NumericArtifact, NumericClaim

# Pinned tolerances (#256). Not config — they are the contract, not a knob.
_SUM_REL_TOLERANCE = 0.005  # 0.5% relative, exact-to-rounding
_WEIGHT_SUM_TOLERANCE = 0.01  # ±1% around 1.0
_DEFAULT_MAX_REPAIR_ROUNDS = 2

# A refetch returns a fresh envelope for a stale figure, or None if unavailable.
RefetchFn = Callable[[str, Any], Any]


@dataclass(frozen=True)
class VerifierFailure:
    """One blocking check failure, named so the log/disclosure can cite it."""

    check: str  # "provenance" | "freshness" | "arithmetic" | "sanity"
    detail: str


@dataclass
class VerifierResult:
    """Outcome of :func:`verify_analysis`.

    ``passed`` gates rendering: a numeric canvas artifact renders unqualified
    only when ``passed`` is True. Otherwise ``disclosure`` carries the explicit
    incomplete/disclosed message the surface shows instead of a confident answer.
    """

    passed: bool
    failures: list[VerifierFailure] = field(default_factory=list)
    disclosure: str = ""
    repaired: bool = False


def _parse_utc_dt(raw: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _as_of_dt(claim: NumericClaim) -> datetime | None:
    if not claim.as_of:
        return None
    return _parse_utc_dt(claim.as_of)


def _is_stale(claim: NumericClaim, envelope: Any, *, now: datetime) -> bool:
    """Re-judge a claim's freshness at verify time from its envelope's TTL class.

    Mirrors the envelope's own rule (:mod:`market_envelope`): absolute
    ``expires_at`` wins over ``ttl_seconds`` when set. Recomputed here because
    the frozen ``is_stale`` reflects when the tool ran, not now.
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    as_of = _as_of_dt(claim)
    if as_of is None:
        # No timestamp to judge — treated as a provenance gap, not freshness.
        return False
    meta = envelope.get("meta", {}) if isinstance(envelope, dict) else {}
    expires_raw = meta.get("expires_at")
    if expires_raw:
        expires_dt = _parse_utc_dt(str(expires_raw))
        if expires_dt is not None:
            return now > expires_dt
    ttl = meta.get("ttl_seconds")
    if not isinstance(ttl, (int, float)):
        return False
    return (now - as_of).total_seconds() > ttl


def _check_provenance(
    claims: list[NumericClaim], session_tool_calls: dict[str, Any]
) -> list[VerifierFailure]:
    failures: list[VerifierFailure] = []
    for claim in claims:
        if claim.source is None:
            failures.append(
                VerifierFailure(
                    "provenance",
                    f"figure {claim.value}{claim.unit} has no tool-call provenance "
                    "(model recall is not provenance)",
                )
            )
        elif claim.source not in session_tool_calls:
            failures.append(
                VerifierFailure(
                    "provenance",
                    f"figure {claim.value}{claim.unit} cites {claim.source}, "
                    "not a tool call in this session",
                )
            )
    return failures


def _check_freshness(
    claims: list[NumericClaim],
    session_tool_calls: dict[str, Any],
    *,
    now: datetime,
) -> list[VerifierFailure]:
    failures: list[VerifierFailure] = []
    for claim in claims:
        env = session_tool_calls.get(claim.source) if claim.source else None
        if env is None:
            continue  # provenance already flagged this one
        if _is_stale(claim, env, now=now):
            failures.append(
                VerifierFailure(
                    "freshness",
                    f"figure {claim.value}{claim.unit} (as_of {claim.as_of}) is "
                    "past its TTL class",
                )
            )
    return failures


def _check_arithmetic(
    sums: list[dict[str, Any]] | None,
    weight_groups: list[list[NumericClaim]] | None,
) -> list[VerifierFailure]:
    failures: list[VerifierFailure] = []
    for group in sums or []:
        total: NumericClaim = group["total"]
        parts: list[NumericClaim] = group["parts"]
        part_sum = sum(p.value for p in parts)
        denom = abs(total.value) or 1.0
        if abs(part_sum - total.value) / denom > _SUM_REL_TOLERANCE:
            failures.append(
                VerifierFailure(
                    "arithmetic",
                    f"parts sum to {part_sum}, stated total is {total.value}",
                )
            )
    for weights in weight_groups or []:
        wsum = sum(w.value for w in weights)
        if abs(wsum - 1.0) > _WEIGHT_SUM_TOLERANCE:
            failures.append(
                VerifierFailure("arithmetic", f"weights sum to {wsum}, expected ~1.0")
            )
    return failures


def _check_sanity(
    claims: list[NumericClaim],
    weight_groups: list[list[NumericClaim]] | None,
) -> list[VerifierFailure]:
    failures: list[VerifierFailure] = []
    weight_ids = {id(w) for group in (weight_groups or []) for w in group}
    for claim in claims:
        if id(claim) in weight_ids and not (0.0 <= claim.value <= 1.0):
            failures.append(
                VerifierFailure("sanity", f"weight {claim.value} outside [0, 1]")
            )
        if claim.unit in ("shares", "share_count") and claim.value < 0:
            failures.append(
                VerifierFailure("sanity", f"negative share count {claim.value}")
            )
    return failures


def _run_checks(
    artifact: NumericArtifact,
    session_tool_calls: dict[str, Any],
    sums: list[dict[str, Any]] | None,
    weight_groups: list[list[NumericClaim]] | None,
    *,
    now: datetime,
) -> list[VerifierFailure]:
    """Run all four checks in order; every check runs so the log names them all."""
    return (
        _check_provenance(artifact.claims, session_tool_calls)
        + _check_freshness(artifact.claims, session_tool_calls, now=now)
        + _check_arithmetic(sums, weight_groups)
        + _check_sanity(artifact.claims, weight_groups)
    )


def _repair(
    artifact: NumericArtifact,
    session_tool_calls: dict[str, Any],
    refetch: RefetchFn,
    max_rounds: int,
    *,
    now: datetime,
) -> bool:
    """Bounded repair loop: refetch stale figures, update the registry in place.

    Only freshness failures are repairable by refetching — a missing provenance
    or bad arithmetic can't be fixed by a fresh quote. Returns True if any
    figure was refreshed. Bounded by ``max_rounds`` so a persistently-stale
    provider can't spin the loop forever.
    """
    repaired = False
    for _ in range(max_rounds):
        stale = [
            c
            for c in artifact.claims
            if c.source
            and c.source in session_tool_calls
            and _is_stale(c, session_tool_calls[c.source], now=now)
        ]
        if not stale:
            break
        progressed = False
        for claim in stale:
            fresh = refetch(claim.source, session_tool_calls[claim.source])
            if fresh is None:
                continue
            session_tool_calls[claim.source] = fresh
            new_as_of = (
                fresh.get("meta", {}).get("as_of") if isinstance(fresh, dict) else None
            )
            if new_as_of:
                claim.as_of = new_as_of
            repaired = True
            progressed = True
        if not progressed:
            break
    return repaired


def verify_analysis(
    artifact: NumericArtifact,
    *,
    session_tool_calls: dict[str, Any],
    sums: list[dict[str, Any]] | None = None,
    weight_groups: list[list[NumericClaim]] | None = None,
    refetch: RefetchFn | None = None,
    max_repair_rounds: int = _DEFAULT_MAX_REPAIR_ROUNDS,
    turn_logger: Any = None,
) -> VerifierResult:
    """Reconcile a numeric artifact against the session's tool-call envelopes.

    Args:
        artifact: The outgoing numeric artifact ({prose, claims}).
        session_tool_calls: ``{tool_use_id: envelope}`` for this session's tool
            calls. A claim's ``source`` must resolve here to be provenanced.
        sums: Declared reconciliations ``[{"total": claim, "parts": [claim,...]}]``.
        weight_groups: Declared weight groups; each list should sum to ~1.0.
        refetch: Optional bounded repair callback ``(tool_use_id, envelope) ->
            fresh_envelope | None`` used to refresh stale figures.
        max_repair_rounds: Cap on repair iterations (no infinite loop).
        turn_logger: Optional :class:`TurnLogger`; the verifier decision is logged.

    Returns:
        A :class:`VerifierResult`. ``passed`` gates rendering; on failure
        ``disclosure`` carries the explicit message shown instead of a confident
        answer.
    """
    now = datetime.now(timezone.utc)
    failures = _run_checks(artifact, session_tool_calls, sums, weight_groups, now=now)

    repaired = False
    # Repair only when the sole blockers are freshness failures — refetching a
    # quote can't supply missing provenance or fix bad arithmetic.
    if failures and refetch and all(f.check == "freshness" for f in failures):
        repaired = _repair(
            artifact, session_tool_calls, refetch, max_repair_rounds, now=now
        )
        if repaired:
            now = datetime.now(timezone.utc)
            failures = _run_checks(
                artifact, session_tool_calls, sums, weight_groups, now=now
            )

    passed = not failures
    disclosure = ""
    if not passed:
        checks = sorted({f.check for f in failures})
        shown = failures[:5]
        detail_text = "; ".join(f.detail for f in shown)
        if len(failures) > len(shown):
            detail_text += f" (+{len(failures) - len(shown)} more)"
        disclosure = (
            "Incomplete: numeric result withheld pending "
            + ", ".join(checks)
            + " — "
            + detail_text
        )

    if turn_logger is not None:
        _log_decision(turn_logger, passed, failures, repaired)

    return VerifierResult(
        passed=passed, failures=failures, disclosure=disclosure, repaired=repaired
    )


def _format_claim_label(claim: NumericClaim) -> str:
    """Human-readable label for a claim when raw matched text isn't set."""
    if claim.raw:
        return claim.raw
    if claim.unit == "usd":
        return f"${claim.value:g}"
    if claim.unit == "percent":
        return f"{claim.value:g}%"
    if claim.unit == "ratio":
        return f"{claim.value:g}x"
    return f"{claim.value:g}{claim.unit}"


def build_verification_summary(
    artifact: NumericArtifact,
    result: VerifierResult,
    session_tool_calls: dict[str, Any],
) -> dict[str, Any]:
    """Build a compact, deduplicated provenance summary for UI inline tagging.

    Nothing is withheld — unverified and stale figures are returned as structured
    entries so the frontend can tag them inline and render a collapsible pill.
    """
    now = datetime.now(timezone.utc)
    unverified: list[dict[str, Any]] = []
    seen_unverified: set[str] = set()
    stale: list[dict[str, Any]] = []
    seen_stale: set[str] = set()
    verified_count = 0

    for claim in artifact.claims:
        label = _format_claim_label(claim)
        if claim.source is None or claim.source not in session_tool_calls:
            if label not in seen_unverified:
                seen_unverified.add(label)
                unverified.append(
                    {
                        "raw": label,
                        "value": claim.value,
                        "unit": claim.unit,
                        "reason": "not_in_tool_results",
                    }
                )
        else:
            env = session_tool_calls.get(claim.source)
            if env is not None and _is_stale(claim, env, now=now):
                if label not in seen_stale:
                    seen_stale.add(label)
                    stale.append(
                        {
                            "raw": label,
                            "value": claim.value,
                            "unit": claim.unit,
                            "as_of": claim.as_of,
                        }
                    )
            else:
                verified_count += 1

    return {
        "total_claims": len(artifact.claims),
        "verified_count": verified_count,
        "unverified_count": len(unverified),
        "stale_count": len(stale),
        "unverified": unverified,
        "stale": stale,
        "checks_failed": sorted({f.check for f in result.failures}),
    }


def _log_decision(
    turn_logger: Any,
    passed: bool,
    failures: list[VerifierFailure],
    repaired: bool,
) -> None:
    """Record the verifier decision in the turn log (content-free check names)."""
    turn_logger.log_verify_analysis(
        passed=passed,
        failed_checks=sorted({f.check for f in failures}),
        repaired=repaired,
    )

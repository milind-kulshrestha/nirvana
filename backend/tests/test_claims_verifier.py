"""Blocking claims verifier (#256, part of #201 H1 guardrails floor).

Before a numeric canvas artifact renders, ``verify_analysis`` reconciles the
figures it presents against the current session's tool-call envelopes. Checks run
in order — provenance completeness, freshness vs TTL class, arithmetic
(totals = sum of parts, weights ~ 1.0), sanity bounds. A failure blocks the
unqualified artifact; a bounded repair loop refetches stale inputs and
recomputes; an unresolved failure is disclosed, never silently downgraded.

The verifier consumes ``NumericArtifact``/``NumericClaim`` from #261 and the
envelope freshness metadata from #262 — it never re-fetches market data except
through the caller-supplied bounded repair refetch.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.lib.agent.claims_verifier import (
    VerifierResult,
    verify_analysis,
)
from app.lib.agent.numeric_claims import (
    NumericArtifact,
    NumericClaim,
    claim_from_tool_result,
)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _fresh_now() -> datetime:
    return datetime.now(timezone.utc)


def _envelope(
    *, as_of, ttl_seconds=900, source="yfinance", expires_at=None, symbol="SPY"
):
    """A market envelope as tools receive it from market_data.* (#262)."""
    meta = {
        "symbol": symbol,
        "as_of": _iso(as_of),
        "source": source,
        "ttl_seconds": ttl_seconds,
        "is_stale": False,
        "expires_at": _iso(expires_at) if expires_at is not None else None,
    }
    return {"data": {"price": 431.25}, "meta": meta}


def _session(**envelopes):
    """Map of tool_use_id -> envelope, the current session's tool-call registry."""
    return dict(envelopes)


# ── provenance completeness ───────────────────────────────────────────────


def test_figure_with_no_tool_call_provenance_blocks():
    # A model-recalled figure (source: null) is not provenance — block it.
    artifact = NumericArtifact(
        prose="Its long-run ratio is ~3.14.",
        claims=[NumericClaim(value=3.14, unit="ratio", as_of=None, source=None)],
    )
    result = verify_analysis(artifact, session_tool_calls={})
    assert isinstance(result, VerifierResult)
    assert result.passed is False
    assert any(f.check == "provenance" for f in result.failures)


def test_figure_source_not_in_session_blocks():
    # source points at an id that never ran this session — fabricated, block.
    artifact = NumericArtifact(
        prose="SPY at $431.25.",
        claims=[
            NumericClaim(
                value=431.25, unit="USD", as_of=_iso(_fresh_now()), source="toolu_ghost"
            )
        ],
    )
    result = verify_analysis(artifact, session_tool_calls={})
    assert result.passed is False
    assert any(f.check == "provenance" for f in result.failures)


def test_fully_provenanced_fresh_figure_passes():
    now = _fresh_now()
    env = _envelope(as_of=now)
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=env
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])
    result = verify_analysis(artifact, session_tool_calls=_session(toolu_price1=env))
    assert result.passed is True
    assert result.failures == []


# ── freshness vs TTL class ─────────────────────────────────────────────────


def test_stale_quote_blocks():
    # Quote TTL is 900s; an as_of 30 min old is stale even though is_stale was
    # frozen False when the tool ran — freshness is recomputed at verify time.
    stale = _fresh_now() - timedelta(seconds=1800)
    env = _envelope(as_of=stale, ttl_seconds=900)
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=env
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])
    result = verify_analysis(artifact, session_tool_calls=_session(toolu_price1=env))
    assert result.passed is False
    assert any(f.check == "freshness" for f in result.failures)


def test_fundamentals_fresh_until_next_filing():
    # Fundamentals use an absolute expiry (next filing), not the 900s ttl.
    old = _fresh_now() - timedelta(days=30)
    future_filing = _fresh_now() + timedelta(days=30)
    env = _envelope(
        as_of=old, ttl_seconds=86400, source="sec_edgar", expires_at=future_filing
    )
    claim = claim_from_tool_result(
        value=1.5e9, unit="USD", tool_use_id="toolu_fund", envelope=env
    )
    artifact = NumericArtifact(prose="Revenue $1.5B.", claims=[claim])
    result = verify_analysis(artifact, session_tool_calls=_session(toolu_fund=env))
    assert result.passed is True


# ── arithmetic: totals = sum of parts ──────────────────────────────────────


def test_corrupted_total_blocks():
    now = _fresh_now()
    env = _envelope(as_of=now)
    parts = [
        claim_from_tool_result(value=100.0, unit="USD", tool_use_id="a", envelope=env),
        claim_from_tool_result(value=50.0, unit="USD", tool_use_id="b", envelope=env),
    ]
    # Stated total 200 but parts sum to 150 — corrupted.
    total = claim_from_tool_result(
        value=200.0, unit="USD", tool_use_id="c", envelope=env
    )
    artifact = NumericArtifact(prose="Total 200.", claims=parts + [total])
    result = verify_analysis(
        artifact,
        session_tool_calls=_session(a=env, b=env, c=env),
        sums=[{"total": total, "parts": parts}],
    )
    assert result.passed is False
    assert any(f.check == "arithmetic" for f in result.failures)


def test_total_within_rounding_tolerance_passes():
    now = _fresh_now()
    env = _envelope(as_of=now)
    parts = [
        claim_from_tool_result(
            value=100.004, unit="USD", tool_use_id="a", envelope=env
        ),
        claim_from_tool_result(value=50.003, unit="USD", tool_use_id="b", envelope=env),
    ]
    total = claim_from_tool_result(
        value=150.0, unit="USD", tool_use_id="c", envelope=env
    )
    artifact = NumericArtifact(prose="Total 150.", claims=parts + [total])
    result = verify_analysis(
        artifact,
        session_tool_calls=_session(a=env, b=env, c=env),
        sums=[{"total": total, "parts": parts}],
    )
    assert result.passed is True


def test_weights_must_sum_to_one():
    now = _fresh_now()
    env = _envelope(as_of=now)
    weights = [
        claim_from_tool_result(value=0.5, unit="weight", tool_use_id="a", envelope=env),
        claim_from_tool_result(value=0.3, unit="weight", tool_use_id="b", envelope=env),
    ]  # sums to 0.8, not ~1.0
    artifact = NumericArtifact(prose="Weights.", claims=weights)
    result = verify_analysis(
        artifact,
        session_tool_calls=_session(a=env, b=env),
        weight_groups=[weights],
    )
    assert result.passed is False
    assert any(f.check == "arithmetic" for f in result.failures)


def test_weights_within_one_percent_pass():
    now = _fresh_now()
    env = _envelope(as_of=now)
    weights = [
        claim_from_tool_result(
            value=0.501, unit="weight", tool_use_id="a", envelope=env
        ),
        claim_from_tool_result(
            value=0.503, unit="weight", tool_use_id="b", envelope=env
        ),
    ]  # 1.004, within +-1%
    artifact = NumericArtifact(prose="Weights.", claims=weights)
    result = verify_analysis(
        artifact,
        session_tool_calls=_session(a=env, b=env),
        weight_groups=[weights],
    )
    assert result.passed is True


# ── sanity bounds ──────────────────────────────────────────────────────────


def test_weight_out_of_bounds_blocks():
    now = _fresh_now()
    env = _envelope(as_of=now)
    claim = claim_from_tool_result(
        value=1.4, unit="weight", tool_use_id="a", envelope=env
    )
    artifact = NumericArtifact(prose="Weight 1.4.", claims=[claim])
    result = verify_analysis(
        artifact, session_tool_calls=_session(a=env), weight_groups=[[claim]]
    )
    assert result.passed is False
    assert any(f.check == "sanity" for f in result.failures)


def test_negative_share_count_blocks():
    now = _fresh_now()
    env = _envelope(as_of=now)
    claim = claim_from_tool_result(
        value=-10.0, unit="shares", tool_use_id="a", envelope=env
    )
    artifact = NumericArtifact(prose="-10 shares.", claims=[claim])
    result = verify_analysis(artifact, session_tool_calls=_session(a=env))
    assert result.passed is False
    assert any(f.check == "sanity" for f in result.failures)


# ── bounded repair loop ────────────────────────────────────────────────────


def test_repair_loop_refetches_stale_and_reverifies():
    stale = _fresh_now() - timedelta(seconds=1800)
    stale_env = _envelope(as_of=stale, ttl_seconds=900)
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=stale_env
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])

    calls = {"n": 0}

    def refetch(tool_use_id, envelope):
        # Return a fresh envelope for the same figure.
        calls["n"] += 1
        return _envelope(as_of=_fresh_now(), ttl_seconds=900)

    result = verify_analysis(
        artifact,
        session_tool_calls=_session(toolu_price1=stale_env),
        refetch=refetch,
    )
    assert calls["n"] == 1
    assert result.passed is True
    assert result.repaired is True


def test_repair_loop_is_bounded_no_infinite_loop():
    stale = _fresh_now() - timedelta(seconds=1800)
    stale_env = _envelope(as_of=stale, ttl_seconds=900)
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=stale_env
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])

    calls = {"n": 0}

    def always_stale(tool_use_id, envelope):
        # Refetch keeps returning stale data — verifier must give up, not loop.
        calls["n"] += 1
        return _envelope(as_of=stale, ttl_seconds=900)

    result = verify_analysis(
        artifact,
        session_tool_calls=_session(toolu_price1=stale_env),
        refetch=always_stale,
        max_repair_rounds=2,
    )
    assert calls["n"] <= 2
    assert result.passed is False
    assert any(f.check == "freshness" for f in result.failures)


# ── unresolved failure surfaces as disclosed, never confident ──────────────


def test_unresolved_failure_is_disclosed_not_confident():
    artifact = NumericArtifact(
        prose="Its long-run ratio is ~3.14.",
        claims=[NumericClaim(value=3.14, unit="ratio", as_of=None, source=None)],
    )
    result = verify_analysis(artifact, session_tool_calls={})
    assert result.passed is False
    # A disclosure string exists and names the unresolved figure/check.
    assert result.disclosure
    assert "provenance" in result.disclosure.lower()


# ── verifier decisions land in the turn log ────────────────────────────────


def test_verifier_decision_logged(tmp_path):
    from app.lib.agent.turn_logger import TurnLogger, read_log

    tl = TurnLogger(conversation_id=99, detailed=True, log_dir=tmp_path)
    artifact = NumericArtifact(
        prose="ratio ~3.14.",
        claims=[NumericClaim(value=3.14, unit="ratio", as_of=None, source=None)],
    )
    result = verify_analysis(artifact, session_tool_calls={}, turn_logger=tl)
    assert result.passed is False

    entries = read_log(99, log_dir=tmp_path)
    verify_events = [e for e in entries if e.get("event") == "verify_analysis"]
    assert len(verify_events) == 1
    assert verify_events[0]["passed"] is False
    assert "provenance" in verify_events[0]["failed_checks"]


def test_passing_verification_logged(tmp_path):
    from app.lib.agent.turn_logger import TurnLogger, read_log

    tl = TurnLogger(conversation_id=100, detailed=True, log_dir=tmp_path)
    now = _fresh_now()
    env = _envelope(as_of=now)
    claim = claim_from_tool_result(
        value=431.25, unit="USD", tool_use_id="toolu_price1", envelope=env
    )
    artifact = NumericArtifact(prose="SPY at $431.25.", claims=[claim])
    result = verify_analysis(
        artifact, session_tool_calls=_session(toolu_price1=env), turn_logger=tl
    )
    assert result.passed is True

    entries = read_log(100, log_dir=tmp_path)
    verify_events = [e for e in entries if e.get("event") == "verify_analysis"]
    assert len(verify_events) == 1
    assert verify_events[0]["passed"] is True
    assert verify_events[0]["failed_checks"] == []

"""Signal outcome evaluator — closes the LEARN loop on briefing signals.

Evaluates historical symbol-scoped ``Signal`` rows that are at least
``lookback_days`` old (default 7) and have no ``outcome_score`` yet, comparing
the symbol's closing price on/near ``run_date`` against its closing price after
``lookback_days`` in DuckDB/yfinance. Populates ``outcome_score`` (realized %
return) and ``outcome_note`` (human-readable outcome summary) and posts an
``outcome_review`` item into the Companion Inbox when signals are scored.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

logger = logging.getLogger(__name__)


def _closest_close(rows: list[dict], target: date, max_gap_days: int = 5) -> tuple[date, float] | None:
    """Find the trading day close on or immediately after *target* (within max_gap_days)."""
    best: tuple[int, date, float] | None = None
    for row in rows:
        raw_d = row.get("date")
        close = row.get("close")
        if raw_d is None or close is None:
            continue
        try:
            d = date.fromisoformat(str(raw_d)[:10])
        except ValueError:
            continue
        delta = (d - target).days
        if 0 <= delta <= max_gap_days:
            if best is None or delta < best[0]:
                best = (delta, d, float(close))
    if best is None:
        return None
    return best[1], best[2]


def evaluate_signal_outcomes(
    db,
    *,
    today: date | None = None,
    lookback_days: int = 7,
    history_fn=None,
) -> dict:
    """Score unscored symbol signals older than *lookback_days*.

    Returns ``{"evaluated": int, "skipped": int, "avg_return_pct": float | None}``.
    """
    from app.models.briefing import BriefingRun, Signal
    from app.models.inbox_item import InboxItem

    today = today or date.today()
    cutoff = today - timedelta(days=lookback_days)

    if history_fn is None:
        from app.lib import market_data

        history_fn = lambda sym: market_data.get_history(sym, months=2)  # noqa: E731

    pending = (
        db.query(Signal, BriefingRun)
        .join(BriefingRun, Signal.run_id == BriefingRun.id)
        .filter(
            Signal.subject_type == "symbol",
            Signal.outcome_score.is_(None),
            BriefingRun.run_date <= cutoff,
        )
        .all()
    )
    if not pending:
        return {"evaluated": 0, "skipped": 0, "avg_return_pct": None}

    history_cache: dict[str, list[dict]] = {}
    evaluated = 0
    skipped = 0
    returns: list[float] = []
    by_user_notes: dict[int, list[str]] = {}

    for sig, run in pending:
        sym = sig.subject.upper()
        if sym not in history_cache:
            try:
                env = history_fn(sym)
                history_cache[sym] = (env or {}).get("data") or []
            except Exception:
                history_cache[sym] = []

        rows = history_cache[sym]
        start_pt = _closest_close(rows, run.run_date)
        end_pt = _closest_close(rows, run.run_date + timedelta(days=lookback_days))
        if not start_pt or not end_pt or start_pt[1] <= 0:
            skipped += 1
            continue

        pct = round(((end_pt[1] - start_pt[1]) / start_pt[1]) * 100.0, 2)
        sig.outcome_score = pct
        sig.outcome_note = (
            f"{lookback_days}d move {pct:+.2f}% "
            f"(${start_pt[1]:.2f} on {start_pt[0].isoformat()} → "
            f"${end_pt[1]:.2f} on {end_pt[0].isoformat()})"
        )
        evaluated += 1
        returns.append(pct)
        by_user_notes.setdefault(run.user_id, []).append(f"{sym} ({sig.signal_type}): {pct:+.1f}%")

    for user_id, notes in by_user_notes.items():
        avg_ret = round(sum(returns) / len(returns), 2) if returns else 0.0
        db.add(
            InboxItem(
                user_id=user_id,
                kind="outcome_review",
                title=f"Signal Outcome Review ({len(notes)} scored)",
                summary=f"Avg {lookback_days}d move: {avg_ret:+.2f}%. " + " · ".join(notes[:6]),
                status="unread",
                meta_json={"evaluated": len(notes), "avg_return_pct": avg_ret},
            )
        )

    db.commit()
    return {
        "evaluated": evaluated,
        "skipped": skipped,
        "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
    }


def run_signal_outcome_job() -> None:
    """Scheduler entrypoint: score mature briefing signals against realized prices."""
    try:
        from app.database import SessionLocal

        db = SessionLocal()
        try:
            stats = evaluate_signal_outcomes(db)
            if stats["evaluated"]:
                logger.info(
                    "Signal outcomes: evaluated=%d avg_return=%.2f%%",
                    stats["evaluated"],
                    stats["avg_return_pct"] or 0.0,
                )
        finally:
            db.close()
    except Exception:
        logger.exception("Scheduler: run_signal_outcome_job failed")

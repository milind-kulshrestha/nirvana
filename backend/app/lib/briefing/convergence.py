"""Signal convergence — independent signals stacking on one subject (#184).

Pure read-side over ``signals`` (schema D, docs/plans/2026-07-20-market-
intelligence-layer.md §1). Rows are filtered in SQL and clustered in Python,
so the query stays dialect-safe across SQLite and Postgres.
"""

import datetime
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models.briefing import Signal

REGIME_SUBJECT = "__regime__"
MIN_SIGNALS = 2
MAX_CLUSTERS = 10


def _recency_bonus(newest: datetime.date, today: datetime.date) -> int:
    age = (today - newest).days
    return 10 if age <= 2 else 5 if age <= 7 else 0


def convergence(db: Session, user_id: int, window_days: int = 14) -> list[dict]:
    """Clusters of >=2 signals on one subject within the window, best first."""
    today = datetime.date.today()
    rows = (
        db.query(Signal)
        .filter(
            Signal.user_id == user_id,
            Signal.run_date >= today - datetime.timedelta(days=window_days),
            Signal.subject != REGIME_SUBJECT,
        )
        .order_by(Signal.run_date.desc(), Signal.id.desc())
        .all()
    )

    groups: dict[tuple[str, str], list[Signal]] = defaultdict(list)
    for r in rows:
        groups[(r.subject.upper(), r.subject_type)].append(r)

    clusters = []
    for sigs in groups.values():
        if len(sigs) < MIN_SIGNALS:
            continue
        types = sorted({s.signal_type for s in sigs})
        scores = [s.score for s in sigs if s.score is not None]
        avg_score = sum(scores) / len(scores) if scores else 0
        # ponytail: weights are a first cut (worldmonitor signal-aggregator.ts:548); tune on real history
        score = min(
            100,
            len(types) * 20
            + min(30, len(sigs) * 6)
            + _recency_bonus(sigs[0].run_date, today)
            + avg_score / 5,
        )
        clusters.append(
            {
                "subject": sigs[0].subject,  # newest row's spelling
                "subject_type": sigs[0].subject_type,
                "window_days": window_days,
                "signal_count": len(sigs),
                "distinct_types": len(types),
                "convergence_score": int(round(score)),
                "signal_types": types,
                "signals": [
                    {
                        "signal_id": s.id,
                        "run_date": s.run_date.isoformat(),
                        "signal_type": s.signal_type,
                        "score": s.score,
                        "why_now": s.why_now,
                    }
                    for s in sigs
                ],
            }
        )

    clusters.sort(key=lambda c: (-c["convergence_score"], c["subject"]))
    return clusters[:MAX_CLUSTERS]

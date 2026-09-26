"""Tests for signal convergence (issue #184, schema D)."""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.briefing.convergence import convergence
from app.models.briefing import BriefingRun, Signal
from app.models.user import User

TODAY = datetime.date.today()


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.add(User(id=2, email="other@nirvana.app", password_hash="x"))
    session.commit()
    run = BriefingRun(user_id=1, run_date=TODAY, status="completed")
    session.add(run)
    session.commit()
    session.run_id = run.id
    yield session
    session.close()


def _sig(db, subject, signal_type, days_ago=0, score=None, **kw):
    kw.setdefault("user_id", 1)
    db.add(
        Signal(
            run_id=db.run_id,
            run_date=TODAY - datetime.timedelta(days=days_ago),
            subject=subject,
            subject_type=kw.pop("subject_type", "symbol"),
            signal_type=signal_type,
            evidence="concrete dated evidence",
            score=score,
            **kw,
        )
    )
    db.commit()


def _by_subject(clusters):
    return {c["subject"].upper(): c for c in clusters}


def test_empty_history_returns_empty_list(db):
    assert convergence(db, 1) == []


def test_multi_type_outranks_single_type_and_single_signal_excluded(db):
    for t in ("earnings", "guidance", "macro"):
        _sig(db, "NVDA", t, score=60)
    _sig(db, "AAPL", "earnings", days_ago=1, score=60)
    _sig(db, "AAPL", "earnings", days_ago=1, score=60)
    _sig(db, "MSFT", "earnings", score=90)  # lone signal -> not a cluster

    clusters = convergence(db, 1)
    assert [c["subject"] for c in clusters] == ["NVDA", "AAPL"]
    nvda, aapl = clusters
    assert nvda["convergence_score"] > aapl["convergence_score"]
    assert nvda["distinct_types"] == 3
    assert nvda["signal_types"] == ["earnings", "guidance", "macro"]


def test_score_formula_exact(db):
    # 2 types, 2 signals, today, avg of non-null = 50 -> 40 + 12 + 10 + 10 = 72
    _sig(db, "NVDA", "earnings", score=50)
    _sig(db, "NVDA", "guidance", score=None)
    # 1 type, 2 signals, newest 5d ago, all-null scores -> 20 + 12 + 5 + 0 = 37
    _sig(db, "AMD", "macro", days_ago=5)
    _sig(db, "AMD", "macro", days_ago=6)
    # 1 type, 2 signals, newest 10d ago, avg 33 -> 20 + 12 + 0 + 6.6 = 38.6 -> 39
    _sig(db, "INTC", "macro", days_ago=10, score=33)
    _sig(db, "INTC", "macro", days_ago=11, score=33)
    # capped at 100: 5 types * 20 = 100 before bonuses
    for t in ("a", "b", "c", "d", "e"):
        _sig(db, "TSLA", t, score=100)

    got = {
        k: c["convergence_score"] for k, c in _by_subject(convergence(db, 1)).items()
    }
    assert got == {"NVDA": 72, "AMD": 37, "INTC": 39, "TSLA": 100}
    assert all(isinstance(v, int) for v in got.values())


def test_recency_bonus_two_day_boundary(db):
    _sig(db, "NVDA", "macro", days_ago=2)
    _sig(db, "NVDA", "macro", days_ago=3)
    assert convergence(db, 1)[0]["convergence_score"] == 20 + 12 + 10


def test_window_excludes_old_runs(db):
    _sig(db, "NVDA", "earnings", days_ago=14)  # boundary: included
    _sig(db, "NVDA", "guidance", days_ago=15)  # outside
    _sig(db, "OLD", "earnings", days_ago=20)
    _sig(db, "OLD", "guidance", days_ago=30)
    assert convergence(db, 1) == []

    _sig(db, "NVDA", "macro", days_ago=1)
    (nvda,) = convergence(db, 1)
    assert nvda["signal_count"] == 2
    assert nvda["window_days"] == 14
    assert convergence(db, 1, window_days=30)[0]["subject"] in ("NVDA", "OLD")
    assert len(convergence(db, 1, window_days=30)) == 2


def test_groups_case_insensitive_by_subject_and_type_excludes_regime_and_other_users(
    db,
):
    _sig(db, "nvda", "earnings")
    _sig(db, "NVDA", "guidance")
    _sig(db, "ai-capex", "macro", subject_type="theme")
    _sig(db, "AI-CAPEX", "macro", subject_type="symbol")  # different subject_type
    _sig(db, "__regime__", "macro")
    _sig(db, "__regime__", "risk")
    _sig(db, "NVDA", "macro", user_id=2)

    (nvda,) = convergence(db, 1)
    assert nvda["subject"].upper() == "NVDA"
    assert nvda["signal_count"] == 2


def test_schema_d_shape_sort_and_limit(db):
    for i in range(12):
        _sig(db, f"S{i:02d}", "earnings")
        _sig(db, f"S{i:02d}", "guidance")
    clusters = convergence(db, 1)
    assert len(clusters) == 10
    # equal scores -> subject asc tie-break
    assert [c["subject"] for c in clusters] == [f"S{i:02d}" for i in range(10)]
    c = clusters[0]
    assert set(c) == {
        "subject",
        "subject_type",
        "window_days",
        "signal_count",
        "distinct_types",
        "convergence_score",
        "signal_types",
        "signals",
    }
    assert set(c["signals"][0]) == {
        "signal_id",
        "run_date",
        "signal_type",
        "score",
        "why_now",
    }
    assert c["signals"][0]["run_date"] == TODAY.isoformat()


@pytest.mark.asyncio
async def test_get_signal_convergence_tool_is_read_and_returns_schema_d(db):
    from app.lib.agent.builtin_tools import (
        build_builtin_registry,
        handle_get_signal_convergence,
    )
    from app.lib.agent.result_models import BUILTIN_RESULT_MODELS
    from app.lib.agent.tool_protocol import ToolClassification, ToolContext
    from app.lib.agent.tools import TOOL_DEFINITIONS
    from app.lib.briefing.runner import RUN_ALLOW

    _sig(db, "NVDA", "earnings", score=50)
    _sig(db, "NVDA", "guidance", score=70)
    result = await handle_get_signal_convergence({}, ToolContext(db=db, user_id=1))
    assert result.error is None
    assert result.output["clusters"][0]["subject"] == "NVDA"
    BUILTIN_RESULT_MODELS["get_signal_convergence"].model_validate(result.output)

    tool = build_builtin_registry().get("get_signal_convergence")
    assert tool.classification == ToolClassification.READ
    assert any(d["name"] == "get_signal_convergence" for d in TOOL_DEFINITIONS)
    assert "get_signal_convergence" in RUN_ALLOW

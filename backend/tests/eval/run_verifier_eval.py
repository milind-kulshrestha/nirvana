"""Standalone evaluation runner for the numeric claims verifier (#278).

Usage:
    python tests/eval/run_verifier_eval.py          # from backend/
    pytest tests/test_verifier_eval.py              # CI gate

Reads JSONL fixtures from tests/eval/verifier/, calls verify_analysis on each
record, prints a pass/fail table, and exits non-zero if any record's outcome
differs from its expected_passed flag.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Make app importable when run as a standalone script from backend/.
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.lib.agent.claims_verifier import verify_analysis
from app.lib.agent.numeric_claims import NumericArtifact, NumericClaim


def run_eval(dataset_dir: Path) -> int:
    """Run all JSONL fixtures in dataset_dir. Returns count of unexpected outcomes."""
    records = []
    for path in sorted(dataset_dir.glob("*.jsonl")):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))

    failures = 0
    rows: list[tuple[str, str, str, str | None]] = []
    for rec in records:
        _result, mismatch = _eval_record(rec)
        status = "FAIL" if mismatch else "PASS"
        if mismatch:
            failures += 1
        rows.append((rec["id"], rec["description"], status, mismatch))

    print(f"\n{'ID':<8} {'STATUS':<6}  DESCRIPTION")
    print("-" * 72)
    for rec_id, desc, status, mismatch in rows:
        print(f"{rec_id:<8} {status:<6}  {desc}")
        if mismatch:
            print(f"         !! {mismatch}")

    total = len(rows)
    print(f"\n{total - failures}/{total} passed")
    return failures


def _eval_record(rec: dict) -> tuple[object, str | None]:
    claims = [NumericClaim(**c) for c in rec["artifact"]["claims"]]
    artifact = NumericArtifact(prose=rec["artifact"]["prose"], claims=claims)
    session_tool_calls = dict(rec["session_tool_calls"])

    sums = None
    if rec.get("sums"):
        sums = [
            {
                "total": claims[s["total_idx"]],
                "parts": [claims[i] for i in s["part_idxs"]],
            }
            for s in rec["sums"]
        ]

    weight_groups = None
    if rec.get("weight_groups"):
        weight_groups = [[claims[i] for i in group] for group in rec["weight_groups"]]

    refetch = None
    refetch_map: dict = rec.get("refetch_returns") or {}
    if refetch_map:

        def refetch(tool_use_id: str, _env: object, _m: dict = refetch_map) -> object:
            return _m.get(tool_use_id)

    result = verify_analysis(
        artifact,
        session_tool_calls=session_tool_calls,
        sums=sums,
        weight_groups=weight_groups,
        refetch=refetch,
    )

    expected_passed: bool = rec["expected_passed"]
    expected_checks: set[str] = set(rec.get("expected_checks_failed") or [])
    actual_checks: set[str] = {f.check for f in result.failures}

    if result.passed != expected_passed:
        return result, f"expected passed={expected_passed}, got passed={result.passed}"
    if actual_checks != expected_checks:
        return result, f"expected checks={expected_checks}, got checks={actual_checks}"
    return result, None


if __name__ == "__main__":
    here = Path(__file__).parent
    sys.exit(run_eval(here / "verifier"))

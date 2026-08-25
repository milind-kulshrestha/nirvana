"""CI gate for the verifier eval dataset (closes #278)."""

import subprocess
import sys
from pathlib import Path

_RUNNER = Path(__file__).parent / "eval" / "run_verifier_eval.py"
_BACKEND = Path(__file__).parent.parent


def test_verifier_eval_zero_failures():
    result = subprocess.run(
        [sys.executable, str(_RUNNER)],
        capture_output=True,
        text=True,
        cwd=str(_BACKEND),
    )
    assert result.returncode == 0, result.stdout + result.stderr

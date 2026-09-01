"""Regression: now_what.py must not claim email delivery (issue #209).

Local sendmail is a black hole on this machine (Postfix down, no relay), so the
`send` subcommand used to report a bogus transport success. Reports now publish
to the gh-pages branch instead. This test locks in that `send` never invokes a
mail transport and never claims delivery — it points the user at the gh-pages
publish flow.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# now_what.py lives at the repo root under scripts/, not under backend/.
_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import now_what  # noqa: E402


def test_send_does_not_claim_email_delivery(tmp_path, monkeypatch):
    """send() returns a disabled result and never reports a working transport."""
    html = tmp_path / "report.html"
    html.write_text("<html><body>report</body></html>")

    # Blow up if send() ever shells out to a mail transport.
    def _boom(*args, **kwargs):  # pragma: no cover - only hit on regression
        raise AssertionError("send() must not invoke a subprocess mailer")

    monkeypatch.setattr(now_what.subprocess, "run", _boom, raising=True)

    result = now_what.send(html, recipient=None, subject=None)

    assert result.get("transport") is None
    assert result.get("email_disabled") is True
    # The user must be pointed at the real delivery channel.
    assert "gh-pages" in (result.get("message") or "").lower()


def test_send_cli_reports_email_disabled(tmp_path, capsys, monkeypatch):
    """The `send` CLI path exits non-zero and prints the gh-pages redirect."""
    html = tmp_path / "report.html"
    html.write_text("<html></html>")

    monkeypatch.setattr(now_what.subprocess, "run", lambda *a, **k: None, raising=True)

    rc = now_what.main(["send", "--input", str(html)])
    out = capsys.readouterr().out.lower()

    assert rc != 0
    assert "gh-pages" in out

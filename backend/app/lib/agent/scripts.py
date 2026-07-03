"""Persistent agent scripts (issue #91, epic #89 — Phase 2).

Layer 2 of the "agent that can code" design: an execute_python run dies with the
conversation, but a *script* persists so the agent can save a screen once and
re-run it on demand or on schedule, feeding the living workspace (epic #86).

Storage — one directory per script under ``~/.nirvana/scripts/<slug>/``::

    momentum/
      script.py        the source
      manifest.json    {slug, description, tier, capabilities, params_schema,
                        schedule, created_at, updated_at, last_run}

The tier is **re-derived from the source on every save and every run** (via the
#90 AST classifier), so a saved script can never silently gain capabilities: an
edit that adds ``import requests`` re-classifies to Tier B and re-escalates to
the Ask gate on its next run.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.lib.agent.code_execution import (
    ExecutionResult,
    TierClassification,
    classify_source,
    inject_data_bridge,
    run_python,
)
from app.lib.files import base
from app.lib.files.base import validate_slug

logger = logging.getLogger(__name__)

_SCRIPT_FILE = "script.py"
_MANIFEST_FILE = "manifest.json"
# Runner writes params here for the script to read; never a user artifact.
_PARAMS_FILE = "_params.json"


def _scripts_root() -> Path:
    """Root dir for persistent scripts, created on demand."""
    root = base.NIRVANA_ROOT / "scripts"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _script_dir(slug: str) -> Path:
    validate_slug(slug)
    return _scripts_root() / slug


@dataclass
class ScriptManifest:
    slug: str
    description: str
    code: str
    tier: str  # "A" | "B" — re-derived from code
    capabilities: list[str] = field(default_factory=list)
    params_schema: dict[str, Any] | None = None
    schedule: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None
    last_run: str | None = None

    def to_meta(self) -> dict[str, Any]:
        """The manifest.json payload (everything but the source)."""
        return {
            "slug": self.slug,
            "description": self.description,
            "tier": self.tier,
            "capabilities": list(self.capabilities),
            "params_schema": self.params_schema,
            "schedule": self.schedule,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_run": self.last_run,
        }

    def summary(self) -> dict[str, Any]:
        """Listing shape — manifest without the source body."""
        return self.to_meta()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_script(
    slug: str,
    code: str,
    *,
    description: str = "",
    params_schema: dict[str, Any] | None = None,
    schedule: dict[str, Any] | None = None,
) -> ScriptManifest:
    """Create or overwrite a script, recording its AST-derived tier.

    Re-classifying on every save is the invariant that keeps a saved script
    honest: an edit that adds a risky import re-tiers it to B here, and
    ``run_script`` re-checks again at run time.
    """
    validate_slug(slug)
    classification = classify_source(code)

    existing = get_script(slug)
    created = existing.created_at if existing else _now_iso()
    last_run = existing.last_run if existing else None

    manifest = ScriptManifest(
        slug=slug,
        description=description,
        code=code,
        tier=classification.tier,
        capabilities=list(classification.required_capabilities),
        params_schema=params_schema,
        schedule=schedule,
        created_at=created,
        updated_at=_now_iso(),
        last_run=last_run,
    )

    d = _script_dir(slug)
    d.mkdir(parents=True, exist_ok=True)
    (d / _SCRIPT_FILE).write_text(code)
    (d / _MANIFEST_FILE).write_text(json.dumps(manifest.to_meta(), indent=2))
    return manifest


def get_script(slug: str) -> ScriptManifest | None:
    """Load one script by slug, or None if absent/malformed."""
    validate_slug(slug)
    d = _script_dir(slug)
    meta_path = d / _MANIFEST_FILE
    code_path = d / _SCRIPT_FILE
    if not meta_path.is_file() or not code_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text())
    except json.JSONDecodeError:
        logger.warning("script '%s': malformed manifest, skipping", slug)
        return None
    return ScriptManifest(
        slug=slug,
        description=meta.get("description", ""),
        code=code_path.read_text(),
        tier=meta.get("tier", "B"),
        capabilities=list(meta.get("capabilities", []) or []),
        params_schema=meta.get("params_schema"),
        schedule=meta.get("schedule"),
        created_at=meta.get("created_at"),
        updated_at=meta.get("updated_at"),
        last_run=meta.get("last_run"),
    )


def list_scripts() -> list[ScriptManifest]:
    """Return all saved scripts, sorted by slug."""
    root = _scripts_root()
    out: list[ScriptManifest] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        try:
            validate_slug(entry.name)
        except Exception:
            continue
        m = get_script(entry.name)
        if m is not None:
            out.append(m)
    return out


def delete_script(slug: str) -> bool:
    """Delete a script directory. Returns True if removed, False if absent."""
    import shutil

    d = _script_dir(slug)
    if not d.is_dir():
        return False
    shutil.rmtree(d)
    return True


def classify_script(slug: str) -> TierClassification:
    """Re-classify a saved script from its current source (dynamic tier).

    This is what the ``run_script`` tool's permission hook keys on — the tier is
    always the *current* code's tier, never a stale manifest value.
    """
    m = get_script(slug)
    if m is None:
        raise FileNotFoundError(f"script '{slug}' not found")
    return classify_source(m.code)


def classify_run_script_input(tool_input: dict) -> "ToolClassification":
    """Permission hook for the run_script tool — tier of the *current* source.

    A saved Tier-A script that was edited to add a risky import re-classifies to
    Tier B (WRITE → Ask) here, so it can't run auto-allowed on stale metadata.
    A missing script fails closed to WRITE.
    """
    from app.lib.agent.tool_protocol import ToolClassification

    slug = tool_input.get("slug", "")
    try:
        return classify_script(slug).classification
    except FileNotFoundError:
        return ToolClassification.WRITE


def _stamp_last_run(slug: str, when: str) -> None:
    """Update just the last_run freshness stamp in the manifest."""
    d = _script_dir(slug)
    meta_path = d / _MANIFEST_FILE
    meta = json.loads(meta_path.read_text())
    meta["last_run"] = when
    meta_path.write_text(json.dumps(meta, indent=2))


def run_script(
    slug: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: int | None = None,
) -> ExecutionResult:
    """Re-run a saved script with params; returns the execute_python shape.

    The tier is re-validated from the current source before running (a script
    that gained a risky import is Tier B again). Params are written to the
    workspace and exposed to the script as a ``params`` dict.
    """
    m = get_script(slug)
    if m is None:
        raise FileNotFoundError(f"script '{slug}' not found")

    workspace = _script_dir(slug) / "run"
    workspace.mkdir(parents=True, exist_ok=True)

    # Best-effort data bridge (same as execute_python) so scripts can read the
    # cached market data. A missing cache must not block pure-compute scripts.
    try:
        inject_data_bridge(workspace)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("run_script: data bridge injection failed: %s", exc)

    # Expose params to the script as a top-level ``params`` dict without altering
    # its classification: the JSON lives in the workspace and a tiny stdlib-only
    # preamble loads it (json import stays Tier A).
    (workspace / _PARAMS_FILE).write_text(json.dumps(params or {}))
    preamble = f"import json as _json\nparams = _json.load(open({_PARAMS_FILE!r}))\n"

    kwargs: dict[str, Any] = {"workspace": workspace}
    if timeout is not None:
        kwargs["timeout"] = timeout
    result = run_python(preamble + m.code, **kwargs)

    _stamp_last_run(slug, _now_iso())
    return result


def _is_due(m: ScriptManifest, now: datetime) -> bool:
    """Whether a scheduled script should run at *now* (interval-based)."""
    schedule = m.schedule or {}
    interval = schedule.get("interval_minutes")
    if not interval:
        return False
    if m.last_run is None:
        return True
    try:
        last = datetime.fromisoformat(m.last_run)
    except (ValueError, TypeError):
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return (now - last).total_seconds() >= interval * 60


def run_due_scripts(now: datetime | None = None) -> list[str]:
    """Run every scheduled script that is due; return the slugs that ran.

    Reuses the alerts APScheduler pattern (a single periodic job calls this).
    Each run stamps ``last_run`` as the freshness marker the workspace/Briefing
    surfaces read. Failures are logged and skipped so one bad script can't stall
    the others or crash the scheduler thread.
    """
    now = now or datetime.now(timezone.utc)
    ran: list[str] = []
    for m in list_scripts():
        if not _is_due(m, now):
            continue
        try:
            run_script(m.slug)
            ran.append(m.slug)
        except Exception:
            logger.exception("run_due_scripts: script '%s' failed", m.slug)
    return ran

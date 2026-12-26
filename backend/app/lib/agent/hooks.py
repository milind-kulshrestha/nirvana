"""User-editable lifecycle hooks for the Nirvana agent harness (Epic H3 / #203).

Configuration resolves ``NIRVANA_HOOKS_JSON`` env var -> ``~/.nirvana/hooks.json``
-> default ``{}``.

Supported events:
- ``session_start``: fires once when a turn starts.
- ``pre_tool_use``: fires before ``tool.handler``; exit code 2 blocks the call
  (``error_code="hook_blocked"``); stdout JSON ``{"updated_input": {...}}``
  rewrites the tool input dict.
- ``post_tool_use``: fires after ``tool.handler`` finishes.
- ``pre_compaction``: fires right before scratchpad context compaction.

Any hook timeout, spawn failure, or non-2 non-zero exit is logged as a warning
and never breaks the agent turn.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HOOKS_CONFIG_PATH = Path.home() / ".nirvana" / "hooks.json"
VALID_EVENTS = frozenset(
    {"session_start", "pre_tool_use", "post_tool_use", "pre_compaction"}
)
_DEFAULT_TIMEOUT = 5.0
_MAX_TIMEOUT = 30.0


@dataclass
class HookOutcome:
    """Aggregated result of running all matching hooks for one lifecycle event."""

    blocked: bool = False
    reason: str | None = None
    updated_input: dict[str, Any] | None = None
    additional_context: list[str] = field(default_factory=list)
    ran: int = 0


def load_hooks_config() -> dict[str, list[dict[str, Any]]]:
    """Load hooks config: env ``NIRVANA_HOOKS_JSON`` overrides ``hooks.json``."""
    raw_env = os.environ.get("NIRVANA_HOOKS_JSON")
    data: Any = None
    if raw_env:
        try:
            data = json.loads(raw_env)
        except json.JSONDecodeError:
            logger.warning("hooks: invalid NIRVANA_HOOKS_JSON; ignoring")
            return {}
    else:
        try:
            if not HOOKS_CONFIG_PATH.is_file():
                return {}
            data = json.loads(HOOKS_CONFIG_PATH.read_text())
        except (OSError, json.JSONDecodeError):
            logger.warning("hooks: unreadable hooks config at %s", HOOKS_CONFIG_PATH)
            return {}

    if not isinstance(data, dict):
        return {}

    out: dict[str, list[dict[str, Any]]] = {}
    for event, entries in data.items():
        if event not in VALID_EVENTS or not isinstance(entries, list):
            continue
        valid = [e for e in entries if isinstance(e, dict) and e.get("command")]
        if valid:
            out[event] = valid
    return out


def _matches_tool(matcher: Any, tool_name: str | None) -> bool:
    if not matcher or matcher == "*":
        return True
    if not tool_name:
        return False
    try:
        return re.search(str(matcher), tool_name) is not None
    except re.error:
        logger.warning("hooks: invalid regex matcher %r", matcher)
        return False


def _run_one_hook_sync(
    entry: dict[str, Any], payload: dict[str, Any]
) -> tuple[int | None, str, str]:
    cmd = entry["command"]
    timeout = min(
        max(float(entry.get("timeout", _DEFAULT_TIMEOUT)), 0.5),
        _MAX_TIMEOUT,
    )
    args = cmd if isinstance(cmd, list) else ["/bin/sh", "-c", str(cmd)]
    try:
        proc = subprocess.run(
            args,
            input=json.dumps(payload, default=str),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        logger.warning("hooks: command timed out after %.1fs: %s", timeout, cmd)
        return None, "", "hook timed out"
    except OSError as exc:
        logger.warning("hooks: failed to execute %s: %s", cmd, exc)
        return None, "", str(exc)


async def run_hooks(
    event: str,
    payload: dict[str, Any],
    *,
    tool_name: str | None = None,
) -> HookOutcome:
    """Run all configured hooks for *event* matching *tool_name*."""
    if event not in VALID_EVENTS:
        return HookOutcome()

    cfg = load_hooks_config()
    entries = cfg.get(event)
    if not entries:
        return HookOutcome()

    outcome = HookOutcome()
    current_payload = {"event": event, **payload}
    if tool_name is not None:
        current_payload.setdefault("tool_name", tool_name)

    for entry in entries:
        if not _matches_tool(entry.get("matcher"), tool_name):
            continue
        outcome.ran += 1
        rc, stdout, stderr = await asyncio.to_thread(
            _run_one_hook_sync, entry, current_payload
        )
        if rc is None:
            continue

        parsed_stdout: dict[str, Any] | None = None
        if stdout.strip().startswith("{"):
            try:
                obj = json.loads(stdout.strip())
                if isinstance(obj, dict):
                    parsed_stdout = obj
            except json.JSONDecodeError:
                parsed_stdout = None

        if rc == 2 and event == "pre_tool_use":
            reason = (
                (parsed_stdout or {}).get("reason")
                or stderr.strip()
                or stdout.strip()
                or f"Blocked by pre_tool_use hook for '{tool_name}'"
            )
            outcome.blocked = True
            outcome.reason = str(reason)
            return outcome

        if rc != 0:
            logger.warning(
                "hooks: %s hook exited %s (ignored): %s",
                event,
                rc,
                stderr.strip()[:200],
            )
            continue

        if parsed_stdout:
            if (
                event == "pre_tool_use"
                and isinstance(parsed_stdout.get("updated_input"), dict)
            ):
                outcome.updated_input = dict(parsed_stdout["updated_input"])
                current_payload["tool_input"] = outcome.updated_input
            ctx_text = parsed_stdout.get("additional_context")
            if isinstance(ctx_text, str) and ctx_text.strip():
                outcome.additional_context.append(ctx_text.strip())

    return outcome

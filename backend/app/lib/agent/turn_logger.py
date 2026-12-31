"""Structured JSONL logger for agent turns.

Writes to ``~/.nirvana/logs/{conversation_id}.jsonl``.  Two detail levels:

* **compact** — truncated outputs, summarized data (good for scanning).
* **detailed** — full LLM response text, full tool outputs, permission
  decisions, context events, system-prompt hash.

The active level is read from ``~/.nirvana/config.json`` key ``log_level``
(default ``"detailed"``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_NIRVANA_LOGS = Path.home() / ".nirvana" / "logs"


def _default_log_dir() -> Path:
    """Resolve the log dir, honoring NIRVANA_LOGS_DIR.

    Resolved per call (not at import) so tests can redirect it to a temp dir
    via the env var and never pollute the user's real ~/.nirvana/logs.
    """
    env = os.environ.get("NIRVANA_LOGS_DIR")
    return Path(env) if env else _NIRVANA_LOGS


# Truncation limits for compact mode
_QUERY_LIMIT = 200
_OUTPUT_PREVIEW_LIMIT = 500


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


class TurnLogger:
    """Append-only JSONL logger scoped to one agent turn."""

    def __init__(
        self,
        conversation_id: int | None,
        *,
        detailed: bool | None = None,
        log_dir: Path | str | None = None,
    ):
        self.conversation_id = conversation_id
        # Unique id stamped on every event this turn emits (start/llm/tool/
        # wait-resume/end) so overlapping turns sharing a conversation id can be
        # untangled in telemetry (#230). A resumed turn is a fresh logger → fresh id.
        self.turn_id = uuid.uuid4().hex[:12]
        # Set once turn_end is written, so a catch-all close path (cancel in
        # the tool phase, #321) never double-logs it.
        self.ended = False
        # Overridable so tests can point at a temp dir and never pollute the
        # user's real ~/.nirvana/logs (issue #47).
        self._log_dir = Path(log_dir) if log_dir is not None else _default_log_dir()
        self._log_dir.mkdir(parents=True, exist_ok=True)

        # Resolve detail level
        if detailed is not None:
            self.detailed = detailed
        else:
            self.detailed = self._read_config_level()

        # Accumulators for turn_end summary
        self._turn_start_time: float = time.monotonic()
        self._total_input_tokens: int = 0
        self._total_output_tokens: int = 0
        self._total_cost: float = 0.0
        self._has_cost: bool = False
        self._total_tool_calls: int = 0
        self._iterations: int = 0
        self._response_length: int = 0

    # ------------------------------------------------------------------
    # Logging methods
    # ------------------------------------------------------------------

    def log_turn_start(
        self,
        query: str,
        model: str,
        agent_slug: str | None = None,
        system_prompt: str | None = None,
    ) -> None:
        self._turn_start_time = time.monotonic()
        entry: dict[str, Any] = {
            "event": "turn_start",
            "ts": _now_iso(),
            "cid": self.conversation_id,
            "query": _truncate(query, _QUERY_LIMIT) if not self.detailed else query,
            "model": model,
            "agent_slug": agent_slug,
        }
        if self.detailed and system_prompt:
            entry["system_prompt_hash"] = hashlib.sha256(
                system_prompt.encode()
            ).hexdigest()[:16]
        self._append(entry)

    def log_llm_call(
        self,
        iteration: int,
        input_tokens: int | None,
        output_tokens: int | None,
        cost_usd: float | None,
        duration_ms: int,
        finish_reason: str | None,
        response_text: str | None = None,
        status: str = "complete",
        composition: dict[str, int] | None = None,
        usage: Any = None,
    ) -> None:
        # Coerce defensively: a mocked LiteLLM client yields a MagicMock cost
        # that json.dumps(default=str) would stringify and later crash the log
        # viewer's cost.toFixed(...) (issue #47). Persist float | None only.
        cost = _as_number_or_none(cost_usd)
        self._iterations = max(self._iterations, iteration)
        # Interrupted calls carry unknown usage — keep it null in the entry but
        # contribute 0 to the running totals rather than crashing on None (#230).
        self._total_input_tokens += input_tokens or 0
        self._total_output_tokens += output_tokens or 0
        if cost is not None:
            self._total_cost += cost
            self._has_cost = True
        if response_text:
            self._response_length = len(response_text)

        entry: dict[str, Any] = {
            "event": "llm_call",
            "ts": _now_iso(),
            "iter": iteration,
            "in_tok": input_tokens,
            "out_tok": output_tokens,
            "cost": cost,
            "dur_ms": duration_ms,
            "finish": finish_reason,
            "status": status,
        }
        # Provider-boundary context composition (#257): the harness computes the
        # per-call token breakdown from the exact payload it sent; the logger
        # only records it.
        if composition:
            entry["composition"] = composition
        # Cache metrics (#257): single point of cache-field knowledge. Extract
        # from the LiteLLM usage object when the provider reports them; never
        # fabricate a measured-zero when the provider is silent.
        cache_read, cache_write = _cache_tokens(usage)
        if cache_read is not None:
            entry["cache_read_tokens"] = cache_read
        if cache_write is not None:
            entry["cache_write_tokens"] = cache_write
        if self.detailed and response_text:
            entry["response_text"] = response_text
        self._append(entry)

    def log_tool_call(
        self,
        iteration: int,
        tool_name: str,
        tool_input: dict,
        output: str,
        duration_ms: int,
        success: bool,
        error: str | None = None,
        permission: str | None = None,
        permission_source: str | None = None,
    ) -> None:
        self._total_tool_calls += 1

        entry: dict[str, Any] = {
            "event": "tool_call",
            "ts": _now_iso(),
            "iter": iteration,
            "tool": tool_name,
            "input": tool_input,
            "output_preview": _truncate(output, _OUTPUT_PREVIEW_LIMIT),
            "dur_ms": duration_ms,
            "ok": success,
        }
        if error:
            entry["error"] = error
        if self.detailed:
            entry["output_full"] = output
            if permission:
                entry["perm"] = permission
            if permission_source:
                entry["perm_source"] = permission_source
        self._append(entry)

    _ALWAYS_LOG_CONTEXT_KINDS = frozenset(
        {
            "llm_attempt",
            "cancelled",
            "overflow_retry",
            "overflow_exhausted",
            "breaker_tripped",
            "verifier_retry",
            "waiting_for_action",
            "iteration_limit",
            "duplicate_resume_rejected",
            "child_timeout",
            "error",
            "malformed_tool_args",
            "unmapped_model",
        }
    )

    def log_context_event(
        self,
        kind: str,
        **kwargs: Any,
    ) -> None:
        """Log compaction, overflow retry, or circuit breaker events."""
        if not self.detailed and kind not in self._ALWAYS_LOG_CONTEXT_KINDS:
            return
        entry: dict[str, Any] = {
            "event": "context_event",
            "ts": _now_iso(),
            "kind": kind,
            **kwargs,
        }
        self._append(entry)

    def log_verify_analysis(
        self,
        passed: bool,
        failed_checks: list[str],
        repaired: bool,
    ) -> None:
        """Log a claims-verifier decision (#256).

        Records only the pass/fail verdict, the content-free check names that
        failed, and whether a repair loop ran — never the figures themselves.
        """
        self._append(
            {
                "event": "verify_analysis",
                "ts": _now_iso(),
                "passed": passed,
                "failed_checks": failed_checks,
                "repaired": repaired,
            }
        )

    def log_memory_extraction(
        self,
        kind: str,
        outcome: str,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cost_usd: float | None = None,
        duration_ms: int = 0,
        reason: str | None = None,
    ) -> None:
        """Log a typed memory-extraction outcome with usage/cost (#236).

        ``kind`` is ``"long_term_facts"`` or ``"session_summary"``; ``outcome``
        is one of ``success | no-facts | incomplete | malformed |
        schema-invalid | provider-error``. This records the cost of the
        auxiliary LLM call against turn telemetry. It NEVER logs the extracted
        memory content (facts, summary text, key facts) — only the outcome,
        usage, cost, and a short content-free ``reason`` code.
        """
        cost = _as_number_or_none(cost_usd)
        self._total_input_tokens += input_tokens or 0
        self._total_output_tokens += output_tokens or 0
        if cost is not None:
            self._total_cost += cost
            self._has_cost = True
        entry: dict[str, Any] = {
            "event": "memory_extraction",
            "ts": _now_iso(),
            "kind": kind,
            "outcome": outcome,
            "in_tok": input_tokens,
            "out_tok": output_tokens,
            "cost": cost,
            "dur_ms": duration_ms,
        }
        if reason:
            entry["reason"] = reason
        self._append(entry)

    def log_turn_end(self, response_length: int | None = None) -> None:
        elapsed_ms = int((time.monotonic() - self._turn_start_time) * 1000)
        entry: dict[str, Any] = {
            "event": "turn_end",
            "ts": _now_iso(),
            "iters": self._iterations,
            "in_tok": self._total_input_tokens,
            "out_tok": self._total_output_tokens,
            "cost": self._total_cost if self._has_cost else None,
            "dur_ms": elapsed_ms,
            "tools": self._total_tool_calls,
            "resp_len": response_length if response_length is not None else self._response_length,
        }
        self.ended = True
        self._append(entry)

    # ------------------------------------------------------------------
    # File I/O
    # ------------------------------------------------------------------

    def _append(self, entry: dict) -> None:
        if self.conversation_id is None:
            return
        entry.setdefault("turn_id", self.turn_id)
        filepath = self._log_dir / f"{self.conversation_id}.jsonl"
        try:
            with open(filepath, "a") as f:
                f.write(json.dumps(entry, default=str) + "\n")
        except OSError as e:
            logger.warning("Turn log write failed: %s", e)

    # ------------------------------------------------------------------
    # Config
    # ------------------------------------------------------------------

    @staticmethod
    def _read_config_level() -> bool:
        """Read log_level from ~/.nirvana/config.json; default to detailed."""
        try:
            from app.lib.config_manager import config_manager

            level = config_manager.get("log_level", "detailed")
            return level == "detailed"
        except Exception:
            return True


# ---------------------------------------------------------------------------
# Reader helpers (used by the API route)
# ---------------------------------------------------------------------------


def read_log(conversation_id: int, log_dir: Path | str | None = None) -> list[dict]:
    """Parse all JSONL entries for a conversation.

    Coerces each entry's ``cost`` to ``float | None`` so legacy files polluted
    with a stringified MagicMock (issue #47) render safely downstream.
    """
    base = Path(log_dir) if log_dir is not None else _default_log_dir()
    filepath = base / f"{conversation_id}.jsonl"
    if not filepath.exists():
        return []
    entries: list[dict] = []
    try:
        with open(filepath) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "cost" in entry:
                    entry["cost"] = _as_number_or_none(entry["cost"])
                entries.append(entry)
    except OSError:
        pass
    return entries


def _cache_tokens(usage: Any) -> tuple[int | None, int | None]:
    """Extract (cache_read, cache_write) token counts from a LiteLLM usage object.

    Single point of cache-field knowledge (#257). Returns ``(None, None)`` when
    the provider reports no cache details, so the caller records nothing rather
    than fabricating a measured-zero. Only genuine ints pass through — a
    MagicMock attribute must not leak into the log.
    """
    if usage is None:
        return None, None

    def _int_or_none(value) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    details = getattr(usage, "prompt_tokens_details", None)
    cache_read = (
        _int_or_none(getattr(details, "cached_tokens", None))
        if details is not None
        else None
    )
    if cache_read is None:
        cache_read = _int_or_none(getattr(usage, "cache_read_input_tokens", None))

    cache_write = None
    if details is not None:
        # LiteLLM PromptTokensDetailsWrapper uses cache_creation_tokens; keep
        # cache_write_tokens as fallback for mocks/legacy payloads.
        cache_write = _int_or_none(
            getattr(details, "cache_creation_tokens", None)
        )
        if cache_write is None:
            cache_write = _int_or_none(getattr(details, "cache_write_tokens", None))
    if cache_write is None:
        cache_write = _int_or_none(getattr(usage, "cache_creation_input_tokens", None))

    return cache_read, cache_write


def _as_number_or_none(value) -> float | None:
    """Coerce a logged cost to ``float | None``, tolerating bad/legacy data.

    Unlike :func:`_as_number`, an unparseable value becomes ``None`` (unknown
    cost) rather than ``0.0`` — preserving the "no cost recorded" semantics the
    summary/turn_end paths already encode.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    # Only parse genuine strings — arbitrary objects (e.g. a MagicMock, whose
    # __float__ returns 1.0) must not fabricate a cost.
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _as_number(value) -> float:
    """Coerce a logged value to a number, tolerating None and bad/legacy data.

    Older or test-generated log files may carry non-numeric values (e.g. a
    stringified MagicMock). Those must never break the whole listing, so any
    value that can't be parsed contributes 0.
    """
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def list_logged_conversations() -> list[dict]:
    """List all conversation IDs that have log files, with metadata."""
    base = _default_log_dir()
    if not base.exists():
        return []
    results: list[dict] = []
    for path in sorted(
        base.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        stem = path.stem
        try:
            cid = int(stem)
        except ValueError:
            continue
        # Quick scan: count events, find last timestamp and totals
        event_count = 0
        last_ts = None
        total_cost = 0.0
        has_cost = False
        total_in_tok = 0
        total_out_tok = 0
        total_tools = 0
        try:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                        event_count += 1
                        last_ts = entry.get("ts", last_ts)
                        event = entry.get("event")
                        # Aggregate ground-truth per-call records so interrupted
                        # turns without turn_end still report accurate cost,
                        # tokens, and tool calls (#233).
                        if event in ("llm_call", "memory_extraction"):
                            c = _as_number_or_none(entry.get("cost"))
                            if c is not None:
                                total_cost += c
                                has_cost = True
                            total_in_tok += int(_as_number(entry.get("in_tok")))
                            total_out_tok += int(_as_number(entry.get("out_tok")))
                        elif event == "tool_call":
                            total_tools += 1
                    except json.JSONDecodeError:
                        pass
        except OSError:
            continue
        results.append(
            {
                "conversation_id": cid,
                "event_count": event_count,
                "last_ts": last_ts,
                "total_cost": total_cost if has_cost else None,
                "total_input_tokens": total_in_tok,
                "total_output_tokens": total_out_tok,
                "total_tool_calls": total_tools,
            }
        )
    return results

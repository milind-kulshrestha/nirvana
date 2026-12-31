"""Append-only JSONL scratchpad for agent work on a single query.

Port of Dexter's src/agent/scratchpad.ts.
"""

import json
import logging
import re
import string
from datetime import datetime, timezone
from hashlib import md5
from pathlib import Path

import litellm

from app.lib.agent.models import DEFAULT_MODEL

logger = logging.getLogger(__name__)

_NIRVANA_DIR = Path.home() / ".nirvana"

# Soft call limits by tool or composite prefix ("stocks:*", "macro:*", ...).
# Data fan-out and analytics tools need headroom for multi-asset / multi-series
# research; repetitive identical calls are still caught by query similarity.
_TOOL_SOFT_LIMITS: dict[str, int] = {
    "stocks": 12,
    "macro": 12,
    "filings": 10,
    "read_result": 12,
    "web_fetch": 8,
    "execute_python": 8,
    "delegate_task": 6,
    "web_search": 6,
}

_QUERY_ARG_KEYS = (
    "query",
    "search",
    "question",
    "q",
    "text",
    "input",
    "symbol",
    "series_id",
    "url",
    "accession_number",
    "handle",
)


def extract_query_arg(args: dict | None) -> str | None:
    """Extract a representative target/query string from tool arguments."""
    if not isinstance(args, dict):
        return None
    for key in _QUERY_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for list_key in ("symbols", "series_ids", "urls"):
        val = args.get(list_key)
        if isinstance(val, list) and val:
            return ",".join(str(v).strip() for v in val if str(v).strip()) or None
    return None


class Scratchpad:
    """Append-only JSONL log of agent work, scoped to a conversation session.

    File: ~/.nirvana/scratchpad/conv_{id}.jsonl  (session-scoped)
       or ~/.nirvana/scratchpad/{timestamp}_{md5_12}.jsonl  (ad-hoc fallback)

    On init, replays existing log to restore state (crash recovery).
    Context clearing is persisted as ``context_clear`` entries.
    """

    _max_calls_per_tool: int = 3
    _similarity_threshold: float = 0.7

    @staticmethod
    def tool_call_key(tool_name: str, args: dict | None = None) -> str:
        """Return a stable tracking key scoped to ``tool:operation`` for composites."""
        if isinstance(args, dict):
            op = args.get("operation")
            if isinstance(op, str) and op.strip():
                return f"{tool_name}:{op.strip()}"
        return tool_name

    def _limit_for(self, tool_key: str) -> int:
        if tool_key in _TOOL_SOFT_LIMITS:
            return _TOOL_SOFT_LIMITS[tool_key]
        base = tool_key.split(":", 1)[0]
        if base in _TOOL_SOFT_LIMITS:
            return _TOOL_SOFT_LIMITS[base]
        return self._max_calls_per_tool

    def __init__(
        self,
        query: str,
        conversation_id: int | None = None,
        scratchpad_dir: Path | None = None,
        *,
        turn_scoped: bool = False,
    ):
        self._scratchpad_dir = scratchpad_dir or (_NIRVANA_DIR / "scratchpad")
        self._scratchpad_dir.mkdir(parents=True, exist_ok=True)

        if conversation_id is not None:
            self._filepath = self._scratchpad_dir / f"conv_{conversation_id}.jsonl"
        else:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            query_hash = md5(query.encode()).hexdigest()[:12]
            self._filepath = self._scratchpad_dir / f"{timestamp}_{query_hash}.jsonl"

        self._turn_scoped = turn_scoped
        self._tool_call_counts: dict[str, int] = {}
        self._tool_queries: dict[str, list[str]] = {}
        self._cleared_tool_indices: set[int] = set()
        self._entries: list[dict] = []

        # Replay existing log only when session-scoped (e.g., resume after Ask
        # or standalone session inspection). New user turns set turn_scoped=True
        # so prior turns' tool outputs, soft limits, and skill runs never bleed
        # into Turn 2+ while preserving the full append-only JSONL on disk.
        if not turn_scoped and self._filepath.exists():
            self._entries = self._parse_jsonl(self._filepath)
            self._replay_log()

        self._append(
            {
                "type": "init",
                "content": query,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def add_tool_result(
        self,
        tool_name: str,
        args: dict,
        result: str,
        *,
        tool_use_id: str | None = None,
        handle: str | None = None,
    ) -> None:
        """Record a tool result to the scratchpad.

        ``tool_use_id`` keys the session tool-call registry the verifier reads
        (#277); it stays ``None`` for callers that don't carry one.
        ``handle`` exposes the result_store handle (e.g. ``r1``) on both inline
        results and receipts so the model can reference any prior result in
        ``execute_python`` or ``read_result``.
        """
        try:
            parsed = json.loads(result)
        except (json.JSONDecodeError, TypeError):
            parsed = result

        entry: dict = {
            "type": "tool_result",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "toolName": tool_name,
            "args": args,
            "result": parsed,
            "tool_use_id": tool_use_id,
        }
        if handle:
            entry["handle"] = handle
        self._append(entry)

    def get_session_tool_calls(self) -> dict:
        """Return ``{tool_use_id: envelope}`` for entries that carry an id (#277).

        The verifier resolves each figure's provenance against this map. Entries
        with no ``tool_use_id`` (e.g. resume-primed or legacy) are omitted.
        """
        calls: dict = {}
        for entry in self._read_entries():
            if entry.get("type") != "tool_result":
                continue
            tuid = entry.get("tool_use_id")
            if tuid:
                calls[tuid] = entry.get("result")
        return calls

    def add_thinking(self, thought: str) -> None:
        """Record a thinking step."""
        self._append(
            {
                "type": "thinking",
                "content": thought,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def can_call_tool(self, tool_name: str, query: str | None = None) -> dict:
        """Check if a tool call is within soft limits.

        Returns {"allowed": True, "warning": None} or {"allowed": True, "warning": "<message>"}.
        Calls are never hard-blocked — only warned.
        """
        count = self._tool_call_counts.get(tool_name, 0)
        limit = self._limit_for(tool_name)

        if count >= limit:
            return {
                "allowed": True,
                "warning": (
                    f"{tool_name} has been called {count} times (suggested limit: "
                    f"{limit}). Consider a different approach."
                ),
            }

        if count == limit - 1:
            return {
                "allowed": True,
                "warning": (
                    f"{tool_name} is approaching its suggested limit "
                    f"({count + 1}/{limit} calls)."
                ),
            }

        if query:
            previous = self._tool_queries.get(tool_name, [])
            similar = self._find_similar_query(query, previous)
            if similar:
                return {
                    "allowed": True,
                    "warning": (
                        f"{tool_name} was already called with a similar query: "
                        f'"{similar}". Consider using cached results.'
                    ),
                }

        return {"allowed": True, "warning": None}

    def record_tool_call(self, tool_name: str, query: str | None = None) -> None:
        """Record that a tool was called."""
        self._tool_call_counts[tool_name] = self._tool_call_counts.get(tool_name, 0) + 1
        if query:
            if tool_name not in self._tool_queries:
                self._tool_queries[tool_name] = []
            self._tool_queries[tool_name].append(query)

    def get_tool_results(self) -> str:
        """Format all tool results for injection into the iteration prompt."""
        entries = self._read_entries()
        tool_result_entries = [e for e in entries if e.get("type") == "tool_result"]

        parts = []
        for i, entry in enumerate(tool_result_entries):
            if i in self._cleared_tool_indices:
                parts.append(f"[Tool result #{i + 1} cleared from context]")
            else:
                tool_name = entry.get("toolName", "unknown")
                args = entry.get("args", {})
                result = entry.get("result", "")

                # Format args as k=v pairs
                args_str = ", ".join(f"{k}={v!r}" for k, v in args.items())
                result_str = self._stringify_result(result)
                handle = entry.get("handle")
                prefix = f"[{handle}] " if handle else ""
                parts.append(f"### {prefix}{tool_name}({args_str})\n{result_str}")

        return "\n\n".join(parts)

    def format_tool_usage_for_prompt(self) -> str | None:
        """Return tool usage summary for injection into iteration prompt."""
        if not self._tool_call_counts:
            return None

        lines = ["## Tool Usage This Query\n"]
        for tool_name, count in self._tool_call_counts.items():
            limit = self._limit_for(tool_name)
            if count >= limit:
                lines.append(
                    f"- {tool_name}: {count}/{limit} calls (over suggested limit)"
                )
            else:
                lines.append(f"- {tool_name}: {count}/{limit} calls")

        lines.append(
            "\nNote: If a tool isn't returning useful results after several attempts, "
            "consider trying a different tool/approach."
        )
        return "\n".join(lines)

    def clear_oldest_tool_results(self, keep_count: int) -> int:
        """Clear oldest tool results from context and persist to log.

        Returns count of entries cleared.
        """
        entries = self._read_entries()

        active = [
            (i, e)
            for i, e in enumerate(e for e in entries if e.get("type") == "tool_result")
            if i not in self._cleared_tool_indices
        ]

        total_active = len(active)
        to_clear = max(0, total_active - keep_count)

        if to_clear == 0:
            return 0

        newly_cleared: set[int] = set()
        for i, _ in active[:to_clear]:
            self._cleared_tool_indices.add(i)
            newly_cleared.add(i)

        if newly_cleared:
            self._append(
                {
                    "type": "context_clear",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "cleared_indices": sorted(newly_cleared),
                }
            )

        return len(newly_cleared)

    def has_executed_skill(self, skill_name: str) -> bool:
        """Check if a skill has already been invoked in this session."""
        entries = self._read_entries()
        for entry in entries:
            if (
                entry.get("type") == "tool_result"
                and entry.get("toolName") == "skill"
                and isinstance(entry.get("args"), dict)
                and entry["args"].get("skill") == skill_name
            ):
                return True
        return False

    def estimate_tokens(
        self,
        system_prompt: str,
        query: str,
        model: str = DEFAULT_MODEL,
        prior_messages: list[dict] | None = None,
        tools: list[dict] | None = None,
    ) -> int:
        """Estimate token count for the full outgoing request.

        Budgeting must reflect what actually goes over the wire, not just the
        current turn: prior conversation messages and the tool schemas are part
        of every request and can dominate the count (#230). Callers pass the same
        ``context_messages`` and tool schemas the harness sends to LiteLLM.
        """
        tool_results = self.get_tool_results()
        messages = [{"role": "system", "content": system_prompt}]
        if prior_messages:
            messages.extend(prior_messages)
        messages.append({"role": "user", "content": f"{query}\n\n{tool_results}"})
        try:
            return litellm.token_counter(model=model, messages=messages, tools=tools)
        except Exception:
            # Fallback to rough estimate if tokenizer unavailable
            chars = len(system_prompt) + len(query) + len(tool_results)
            chars += sum(len(str(m.get("content", ""))) for m in (prior_messages or []))
            chars += len(str(tools)) if tools else 0
            return int(chars / 3.5)

    # --- Private helpers ---

    def _replay_log(self) -> None:
        """Replay existing log entries to restore state after restart."""
        entries = self._read_entries()
        for entry in entries:
            entry_type = entry.get("type")
            if entry_type == "tool_result":
                args = entry.get("args", {})
                tool_key = self.tool_call_key(entry.get("toolName", ""), args)
                self._tool_call_counts[tool_key] = (
                    self._tool_call_counts.get(tool_key, 0) + 1
                )
                # Restore tool queries for similarity tracking
                query_arg = extract_query_arg(args)
                if query_arg:
                    if tool_key not in self._tool_queries:
                        self._tool_queries[tool_key] = []
                    self._tool_queries[tool_key].append(query_arg)
            elif entry_type == "context_clear":
                for idx in entry.get("cleared_indices", []):
                    self._cleared_tool_indices.add(idx)

    def _append(self, entry: dict) -> None:
        """Append a JSON entry to the scratchpad file and in-memory buffer."""
        # ``agent`` identifies the writer so H2 (#202) parallel agents can tag
        # their entries without a schema migration. None for the primary agent.
        entry.setdefault("agent", None)
        self._entries.append(entry)
        try:
            with open(self._filepath, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as e:
            logger.warning(f"Scratchpad write failed: {e}")

    def _read_entries(self) -> list[dict]:
        """Return active scratchpad entries (in-memory, avoiding repeated disk parses)."""
        return list(self._entries)

    @classmethod
    def read_entries(
        cls, conv_id: int, scratchpad_dir: Path | None = None
    ) -> list[dict]:
        """Read a conversation's JSONL without instantiating (no init write) (#277).

        The clean read interface for external consumers (verification /
        analytics agents) that share the conversation file but must not perturb
        it with an ``init`` entry.
        """
        base = scratchpad_dir or (_NIRVANA_DIR / "scratchpad")
        return cls._parse_jsonl(base / f"conv_{conv_id}.jsonl")

    @staticmethod
    def _parse_jsonl(filepath: Path) -> list[dict]:
        entries = []
        try:
            with open(filepath) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        except OSError:
            pass
        return entries

    def _tokenize(self, query: str) -> set[str]:
        """Tokenize a query for similarity comparison.

        Preserves short tokens (e.g. 1-2 letter tickers like 'GE', 'MS', 'F')
        so distinct short symbols never collapse to empty sets.
        """
        translator = str.maketrans("", "", string.punctuation)
        words = query.translate(translator).lower().split()
        long_words = {w for w in words if len(w) > 2}
        return long_words if long_words else set(words)

    def _jaccard(self, set1: set, set2: set) -> float:
        """Compute Jaccard similarity between two sets."""
        if not set1 or not set2:
            return 0.0
        intersection = set1 & set2
        union = set1 | set2
        return len(intersection) / len(union) if union else 0.0

    def _find_similar_query(self, query: str, previous: list[str]) -> str | None:
        """Return the first previous query with Jaccard similarity >= threshold."""
        norm = query.strip().lower()
        tokens = self._tokenize(query)
        for prev in previous:
            if norm and norm == prev.strip().lower():
                return prev
            prev_tokens = self._tokenize(prev)
            if self._jaccard(tokens, prev_tokens) >= self._similarity_threshold:
                return prev
        return None

    def _stringify_result(self, result) -> str:
        """Convert a result to a string for display."""
        if isinstance(result, str):
            return result
        return json.dumps(result, indent=2)

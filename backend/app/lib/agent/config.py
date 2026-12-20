"""Harness runtime configuration.

Centralizes tuning knobs that were previously scattered as module-level
constants in harness.py. Kept as a plain dataclass so callers can override
per-session or per-test without monkey-patching globals.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class HarnessConfig:
    """Runtime knobs for the agent harness."""

    context_threshold: int = 100_000
    """Token count at which Tier-1 micro-compact fires."""

    keep_tool_uses: int = 5
    """Most-recent tool results to retain on Tier-1 compaction."""

    max_overflow_retries: int = 2
    """Retries allowed on hard `ContextWindowExceededError`."""

    max_verifier_repairs: int = 1
    """Automatic in-turn repair retries when post-draft numeric verification fails."""

    overflow_keep_tool_uses: int = 3
    """Even fewer results kept on hard-overflow retries."""

    max_iterations: int = 15
    """Hard cap on agent-loop iterations per query."""

    tool_breaker_max_consecutive: int = 3
    """Consecutive tool failures before the breaker trips."""

    tool_breaker_max_total: int = 10
    """Total tool failures across the session before the breaker trips."""

    read_concurrency: int = 4
    """Max concurrent read-only tool executions per batch (F-H1)."""

    session_memory_enabled: bool = True
    """Enable end-of-turn session memory extraction (F-M4)."""

    permissions_config: dict = field(default_factory=dict)
    """User permission rules from ~/.nirvana/config.json."""


DEFAULT_HARNESS_CONFIG = HarnessConfig()

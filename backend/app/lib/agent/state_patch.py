"""Structured state patch for write-tool results (F-H2)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class PatchOp(Enum):
    ADD = "add"
    REMOVE = "remove"
    UPDATE = "update"


@dataclass(frozen=True)
class StatePatch:
    """Describes a single state mutation proposed by a write tool."""
    op: PatchOp
    entity: str
    payload: dict[str, Any] | None = None
    before: dict[str, Any] | None = None

    def to_log_dict(self) -> dict:
        return {
            "op": self.op.value,
            "entity": self.entity,
            "before": self.before,
            "after": self.payload,
        }

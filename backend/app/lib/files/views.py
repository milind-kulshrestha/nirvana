"""View file loader (``~/.nirvana/views/<slug>.json``).

A view is an agent-composed dashboard: typed blocks where any data slot holds
either static data or a live binding (``app/lib/bindings.py``):

    {
      "schema_version": 1,
      "title": "Semiconductor Margins",
      "subjects": ["NVDA", "AMD"],
      "blocks": [
        {"kind": "markdown", "content": "## Why margins matter"},
        {"kind": "metric_grid", "items": [{"label": "...", "binding": {...}}]},
        {"kind": "chart", "binding": {"source": "history", "symbol": "NVDA"}},
        {"kind": "table", "columns": [...], "rows": [...]}
      ]
    }

``compute`` is reserved for future sandboxed execution: it validates on save
and round-trips, but nothing resolves or executes it.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.lib.bindings import validate_binding
from app.lib.files.base import (
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    invalidate_caches,
    kind_root,
    register_cache_invalidator,
    slug_path,
    validate_slug,
)
from app.lib.files.research import validate_metric_item

logger = logging.getLogger(__name__)

_KIND = "views"

BLOCK_KINDS = ("markdown", "metric_grid", "table", "chart", "quote_card", "compute")
SCHEMA_VERSION = 1

# Single source of truth for *where bindings live* within each block kind, the
# backend mirror of frontend/src/components/blocks/blockBindings.js
# (BLOCK_BINDING_SLOTS) — the two must stay in sync. A slot path is
# 'block.binding' (one binding on the block) or 'items[].binding' (one binding
# per element of block.items). The collector and the binding-validation pass
# both read this; per-kind structural rules (XOR with static data, required vs
# optional) stay in _validate_block.
BLOCK_BINDING_SLOTS: dict[str, tuple[str, ...]] = {
    "metric_grid": ("items[].binding",),
    "table": ("block.binding",),
    "chart": ("block.binding",),
    "quote_card": ("block.binding",),
    # markdown, compute: no binding slots.
}


def _parse_slot_path(path: str) -> tuple[str | None, str]:
    """'items[].binding' -> ('items', 'binding'); 'block.binding' -> (None, 'binding')."""
    head, field = path.split(".")
    array = head[:-2] if head.endswith("[]") else None
    return array, field


def binding_slots_for_kind(kind: str | None) -> list[tuple[str | None, str]]:
    """Parsed (array, field) slot descriptors for a kind; [] if unbound/unknown."""
    return [_parse_slot_path(p) for p in BLOCK_BINDING_SLOTS.get(kind or "", ())]


@dataclass(frozen=True)
class View:
    slug: str
    title: str
    description: str | None
    subjects: list[str]
    blocks: list[dict[str, Any]]
    schema_version: int
    path: Path
    raw: dict[str, Any]
    workflow: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "title": self.title,
            # The sidebar file browser renders item.name — mirror title there.
            "name": self.title,
            "description": self.description,
            "subjects": list(self.subjects),
            "blocks": [dict(b) for b in self.blocks],
            "schema_version": self.schema_version,
            "workflow": dict(self.workflow) if self.workflow else None,
        }

    def summary(self) -> dict[str, Any]:
        d = self.to_dict()
        d.pop("blocks")
        return d


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _validate_block(slug: str, i: int, block: Any) -> None:
    where = f"view '{slug}' blocks[{i}]"
    if not isinstance(block, dict):
        raise FrontmatterError(f"{where}: block must be a mapping")
    kind = block.get("kind")
    if kind not in BLOCK_KINDS:
        raise FrontmatterError(
            f"{where}: unknown block kind {kind!r}; "
            f"valid kinds: {', '.join(BLOCK_KINDS)}"
        )

    # Per-kind structural rules (presence, XOR-with-static, shapes). Binding
    # *values* are validated below from BLOCK_BINDING_SLOTS, so binding location
    # is single-sourced — these branches only decide whether one is required.
    if kind == "markdown":
        if not isinstance(block.get("content"), str) or not block["content"].strip():
            raise FrontmatterError(f"{where}: markdown block requires 'content'")
    elif kind == "metric_grid":
        items = block.get("items")
        if not isinstance(items, list) or not items:
            raise FrontmatterError(
                f"{where}: metric_grid block requires a non-empty 'items' list"
            )
        for j, item in enumerate(items):
            validate_metric_item(item, f"{where} items[{j}]")
    elif kind == "table":
        has_binding = "binding" in block
        has_static = "columns" in block or "rows" in block
        if has_binding == has_static:
            raise FrontmatterError(
                f"{where}: table block requires either a 'binding' or "
                f"static 'columns' + 'rows' (not both, not neither)"
            )
        if not has_binding:
            cols = block.get("columns")
            rows = block.get("rows")
            if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
                raise FrontmatterError(
                    f"{where}: table 'columns' must be a list of strings"
                )
            if not isinstance(rows, list):
                raise FrontmatterError(f"{where}: table 'rows' must be a list")
    elif kind == "chart":
        has_binding = "binding" in block
        has_series = "series" in block
        if has_binding == has_series:
            raise FrontmatterError(
                f"{where}: chart block requires either a 'binding' or a "
                f"static 'series' (not both, not neither)"
            )
        if has_series and not isinstance(block["series"], list):
            raise FrontmatterError(f"{where}: chart 'series' must be a list")
    elif kind == "quote_card":
        if "binding" not in block:
            raise FrontmatterError(f"{where}: quote_card block requires a 'binding'")
    # compute: reserved — accepted as-is, never resolved or executed.

    # Validate any binding present at a block-level slot. metric_grid item
    # bindings are validated by validate_metric_item above, alongside the rest
    # of each item, so only block-level (array is None) slots are checked here.
    for array, field in binding_slots_for_kind(kind):
        if array is None and field in block:
            err = validate_binding(block[field])
            if err is not None:
                raise FrontmatterError(f"{where}: {err}")


# A workflow makes a view re-runnable: a headless agent turn that carries the
# same persona selectors a user would pick interactively (epic #86, #152). The
# selectors mirror Conversation columns so views_runner can rebuild the agent.
#
# ``schedule`` is a KEYWORD ENUM, not a cron string: each keyword names a slot
# the scheduler actually fires (scheduler.py). A cron string used to validate
# but silently never run — so the enum is the single source of truth, imported
# by the scheduler (no schedule literals live there). Extend the tuple when a
# new scheduler slot exists.
SCHEDULE_MARKET_CLOSE = "market_close"
SCHEDULE_WEEKLY = "weekly"
WORKFLOW_SCHEDULES = (SCHEDULE_MARKET_CLOSE, SCHEDULE_WEEKLY)

_WORKFLOW_STR_FIELDS = ("model", "agent_slug")
_WORKFLOW_LIST_FIELDS = ("skill_slugs", "custom_instruction_slugs")
_WORKFLOW_KEYS = {
    "prompt",
    "schedule",
    "tools",
    *_WORKFLOW_STR_FIELDS,
    *_WORKFLOW_LIST_FIELDS,
}


def _validate_tools(where: str, tools: Any) -> None:
    """``workflow.tools`` is an object with optional 'allow'/'deny' string lists
    (issue #173). The runner merges these over its defaults with user authority."""
    if not isinstance(tools, dict):
        raise FrontmatterError(
            f"{where}: 'tools' must be an object with 'allow'/'deny' lists"
        )
    unknown = set(tools) - {"allow", "deny"}
    if unknown:
        raise FrontmatterError(
            f"{where}: 'tools' has unknown keys {sorted(unknown)}; valid: allow, deny"
        )
    for key in ("allow", "deny"):
        value = tools.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(s, str) for s in value)
        ):
            raise FrontmatterError(f"{where}: 'tools.{key}' must be a list of strings")


def _validate_workflow(slug: str, wf: Any) -> None:
    where = f"view '{slug}': 'workflow'"
    if not isinstance(wf, dict):
        raise FrontmatterError(f"{where} must be an object")

    unknown = set(wf) - _WORKFLOW_KEYS
    if unknown:
        raise FrontmatterError(
            f"{where}: unknown keys {sorted(unknown)}; "
            f"valid keys: {', '.join(sorted(_WORKFLOW_KEYS))}"
        )

    prompt = wf.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise FrontmatterError(f"{where}: 'prompt' is required (non-empty string)")

    schedule = wf.get("schedule")
    if schedule is not None and schedule not in WORKFLOW_SCHEDULES:
        raise FrontmatterError(
            f"{where}: 'schedule' must be one of {', '.join(WORKFLOW_SCHEDULES)} "
            f"(got {schedule!r}); cron strings are not supported"
        )

    for key in _WORKFLOW_STR_FIELDS:
        value = wf.get(key)
        if value is not None and not isinstance(value, str):
            raise FrontmatterError(f"{where}: '{key}' must be a string")

    for key in _WORKFLOW_LIST_FIELDS:
        value = wf.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(s, str) for s in value)
        ):
            raise FrontmatterError(f"{where}: '{key}' must be a list of strings")

    if wf.get("tools") is not None:
        _validate_tools(where, wf["tools"])


def _validate_payload(slug: str, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError(f"view '{slug}' must be a JSON object")

    version = data.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise FrontmatterError(
            f"view '{slug}': unsupported schema_version {version!r} "
            f"(this build supports {SCHEMA_VERSION})"
        )

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise FrontmatterError(f"view '{slug}' missing 'title'")

    description = data.get("description")
    if description is not None and not isinstance(description, str):
        raise FrontmatterError(f"view '{slug}': 'description' must be a string")

    subjects = data.get("subjects", []) or []
    if not isinstance(subjects, list) or not all(isinstance(s, str) for s in subjects):
        raise FrontmatterError(f"view '{slug}': 'subjects' must be a list of strings")

    blocks = data.get("blocks", [])
    if not isinstance(blocks, list):
        raise FrontmatterError(f"view '{slug}': 'blocks' must be a list")
    for i, block in enumerate(blocks):
        _validate_block(slug, i, block)

    workflow = data.get("workflow")
    if workflow is not None:
        _validate_workflow(slug, workflow)

    return data


def collect_bindings(view: View) -> list[dict[str, Any]]:
    """Walk blocks in order and return every binding object (compute skipped).

    The frontend does the same walk client-side; this is the backend twin used
    by tests today and the pinned-refresh scheduler later.
    """
    found: list[dict[str, Any]] = []
    for block in view.blocks:
        for array, field in binding_slots_for_kind(block.get("kind")):
            if array is None:
                if isinstance(block, dict) and field in block:
                    found.append(block[field])
            else:
                for item in block.get(array, []):
                    if isinstance(item, dict) and field in item:
                        found.append(item[field])
    return found


def _build(slug: str, path: Path, data: dict[str, Any]) -> View:
    return View(
        slug=slug,
        title=str(data["title"]),
        description=data.get("description"),
        subjects=list(data.get("subjects", []) or []),
        blocks=[dict(b) for b in data.get("blocks", [])],
        schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        path=path,
        raw=dict(data),
        workflow=dict(data["workflow"]) if data.get("workflow") else None,
    )


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, View] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _scan_disk() -> dict[str, View]:
    root = kind_root(_KIND)
    found: dict[str, View] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".json":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping view file with invalid slug: %s", entry.name)
            continue
        try:
            data = json.loads(entry.read_text())
            _validate_payload(slug, data)
        except (json.JSONDecodeError, FrontmatterError) as exc:
            logger.warning("skipping malformed view '%s': %s", slug, exc)
            continue
        found[slug] = _build(slug, entry, data)
    return found


def _ensure_loaded() -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        current = dir_fingerprint(kind_root(_KIND))
        if _cache_loaded and current == _cache_fingerprint:
            return
        _cache.clear()
        _cache.update(_scan_disk())
        _cache_fingerprint = current
        _cache_loaded = True


def _invalidate(slug: str | None) -> None:
    """Refresh the cache after a write.

    With a known ``slug`` (the common save/delete path), re-read only that one
    file and re-sync the directory fingerprint, so the next access serves the
    warm cache instead of re-scanning + re-parsing every file on disk (GH #24).
    ``slug=None`` (or a cold cache) falls back to a full reset for external or
    unknown changes the fingerprint will catch.
    """
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        if slug is None or not _cache_loaded:
            _cache.clear()
            _cache_loaded = False
            _cache_fingerprint = (0.0, 0)
            return
        try:
            _cache[slug] = load_strict(slug)
        except FileNotFoundError:
            _cache.pop(slug, None)  # deleted
        except (json.JSONDecodeError, FrontmatterError) as exc:
            logger.warning("dropping malformed view '%s' from cache: %s", slug, exc)
            _cache.pop(slug, None)
        # The write changed mtime/count; adopt the new fingerprint so the next
        # _ensure_loaded sees a match and skips the full rescan.
        _cache_fingerprint = dir_fingerprint(kind_root(_KIND))


register_cache_invalidator(_KIND, _invalidate)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_views() -> list[View]:
    """Return all views on disk, sorted by title."""
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda v: v.title.lower())


def get_view(slug: str) -> View | None:
    """Return one view by slug, or None if missing/malformed."""
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def load_strict(slug: str) -> View:
    """Read fresh from disk, bypassing the cache, raising on error."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"view '{slug}' not found at {path}")
    data = json.loads(path.read_text())
    _validate_payload(slug, data)
    return _build(slug, path, data)


def save_view(slug: str, data: dict[str, Any]) -> View:
    """Validate and write a view .json, then refresh the cache."""
    validate_slug(slug)
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(json.dumps(data, indent=2, sort_keys=False))
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def save_view_text(slug: str, text: str) -> View:
    """Write raw editor JSON verbatim after validating shape."""
    validate_slug(slug)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FrontmatterError(f"view '{slug}' invalid JSON: {exc}") from exc
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def read_text(slug: str) -> str:
    """Return the on-disk file contents for editor display."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"view '{slug}' not found at {path}")
    return path.read_text()


def delete_view(slug: str) -> bool:
    """Delete a view file. Returns True if removed, False if absent."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True

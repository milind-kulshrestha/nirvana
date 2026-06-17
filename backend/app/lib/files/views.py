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
        }

    def summary(self) -> dict[str, Any]:
        d = self.to_dict()
        d.pop("blocks")
        return d


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _check_block_binding(slug: str, i: int, block: dict[str, Any]) -> None:
    err = validate_binding(block["binding"])
    if err is not None:
        raise FrontmatterError(f"view '{slug}' blocks[{i}]: {err}")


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
        if has_binding:
            _check_block_binding(slug, i, block)
        else:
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
        if has_binding:
            _check_block_binding(slug, i, block)
        elif not isinstance(block["series"], list):
            raise FrontmatterError(f"{where}: chart 'series' must be a list")
    elif kind == "quote_card":
        if "binding" not in block:
            raise FrontmatterError(f"{where}: quote_card block requires a 'binding'")
        _check_block_binding(slug, i, block)
    # compute: reserved — accepted as-is, never resolved or executed.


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

    return data


def collect_bindings(view: View) -> list[dict[str, Any]]:
    """Walk blocks in order and return every binding object (compute skipped).

    The frontend does the same walk client-side; this is the backend twin used
    by tests today and the pinned-refresh scheduler later.
    """
    found: list[dict[str, Any]] = []
    for block in view.blocks:
        kind = block.get("kind")
        if kind == "metric_grid":
            for item in block.get("items", []):
                if isinstance(item, dict) and "binding" in item:
                    found.append(item["binding"])
        elif kind in ("table", "chart", "quote_card") and "binding" in block:
            found.append(block["binding"])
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


def _invalidate(_slug: str | None) -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        _cache.clear()
        _cache_loaded = False
        _cache_fingerprint = (0.0, 0)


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

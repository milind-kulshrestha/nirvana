"""Custom-instruction loader (``~/.nirvana/custom-instructions/<slug>.md``).

Custom instructions are short reusable prompt fragments threaded into the
session layer:

    ---
    name: Show citations
    description: Append [source] markers to facts.
    ---
    Always cite ...
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.lib.files.base import (
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    invalidate_caches,
    kind_root,
    parse_frontmatter,
    register_cache_invalidator,
    require,
    serialize_with_frontmatter,
    slug_path,
    validate_slug,
)

logger = logging.getLogger(__name__)

_KIND = "custom-instructions"
_REQUIRED = ("name", "description")


@dataclass(frozen=True)
class CustomInstruction:
    slug: str
    name: str
    description: str
    body: str
    path: Path
    raw_frontmatter: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "body": self.body,
        }


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, CustomInstruction] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _build(slug: str, path: Path, text: str) -> CustomInstruction:
    doc = parse_frontmatter(text)
    require(doc.frontmatter, _REQUIRED)
    return CustomInstruction(
        slug=slug,
        name=str(doc.frontmatter["name"]),
        description=str(doc.frontmatter["description"]),
        body=doc.body,
        path=path,
        raw_frontmatter=dict(doc.frontmatter),
    )


def _scan_disk() -> dict[str, CustomInstruction]:
    root = kind_root(_KIND)
    found: dict[str, CustomInstruction] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".md":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping CI with invalid slug: %s", entry.name)
            continue
        try:
            found[slug] = _build(slug, entry, entry.read_text())
        except FrontmatterError as exc:
            logger.warning("skipping malformed CI '%s': %s", slug, exc)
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


def list_instructions() -> list[CustomInstruction]:
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda c: c.name.lower())


def get_instruction(slug: str) -> CustomInstruction | None:
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def load_strict(slug: str) -> CustomInstruction:
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"custom-instruction '{slug}' not found at {path}")
    return _build(slug, path, path.read_text())


def save_instruction(slug: str, meta: dict[str, Any], body: str) -> CustomInstruction:
    validate_slug(slug)
    require(meta, _REQUIRED)
    path = slug_path(_KIND, slug)
    text = serialize_with_frontmatter(meta, body)
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return _build(slug, path, text)


def save_instruction_text(slug: str, text: str) -> CustomInstruction:
    """Write raw editor text verbatim after validating frontmatter."""
    validate_slug(slug)
    obj = _build(slug, slug_path(_KIND, slug), text)
    obj.path.write_text(text)
    invalidate_caches(_KIND, slug)
    return obj


def read_text(slug: str) -> str:
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"custom-instruction '{slug}' not found at {path}")
    return path.read_text()


def delete_instruction(slug: str) -> bool:
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True

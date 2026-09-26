"""Agent file loader (``~/.nirvana/agents/<slug>.md``).

An agent file is markdown with YAML frontmatter and a system-prompt body:

    ---
    name: Macro Strategist
    description: Top-down macro lens
    icon: globe
    model: <model_registry id; defaults to models.DEFAULT_MODEL>
    default_skills: [yield-curve-read]
    default_mcp_servers: [yfinance, sec-edgar]
    default_custom_instructions: [show-citations]
    ---
    You are a macro strategist...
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

_KIND = "agents"
_REQUIRED = ("name", "description")
_LIST_FIELDS = ("default_skills", "default_mcp_servers", "default_custom_instructions")


@dataclass(frozen=True)
class Agent:
    slug: str
    name: str
    description: str
    icon: str | None
    model: str | None
    default_skills: list[str]
    default_mcp_servers: list[str]
    default_custom_instructions: list[str]
    body: str
    path: Path
    raw_frontmatter: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "model": self.model,
            "default_skills": list(self.default_skills),
            "default_mcp_servers": list(self.default_mcp_servers),
            "default_custom_instructions": list(self.default_custom_instructions),
            "body": self.body,
        }


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, Agent] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _build_agent(slug: str, path: Path, text: str) -> Agent:
    doc = parse_frontmatter(text)
    meta = doc.frontmatter
    require(meta, _REQUIRED)

    list_values: dict[str, list[str]] = {}
    for field in _LIST_FIELDS:
        raw = meta.get(field, []) or []
        if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
            raise FrontmatterError(
                f"agent '{slug}' field '{field}' must be a list of strings"
            )
        list_values[field] = list(raw)

    return Agent(
        slug=slug,
        name=str(meta["name"]),
        description=str(meta["description"]),
        icon=meta.get("icon") or None,
        model=meta.get("model") or None,
        default_skills=list_values["default_skills"],
        default_mcp_servers=list_values["default_mcp_servers"],
        default_custom_instructions=list_values["default_custom_instructions"],
        body=doc.body,
        path=path,
        raw_frontmatter=dict(meta),
    )


def _scan_disk() -> dict[str, Agent]:
    root = kind_root(_KIND)
    found: dict[str, Agent] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".md":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping agent file with invalid slug: %s", entry.name)
            continue
        try:
            found[slug] = _build_agent(slug, entry, entry.read_text())
        except FrontmatterError as exc:
            logger.warning("skipping malformed agent '%s': %s", slug, exc)
    return found


def _ensure_loaded() -> None:
    """Lazy load with mtime-based revalidation.

    Caches are correct as long as the directory's fingerprint matches what we
    saw last load. If a user edits a file in Monaco (or the file watcher fires),
    the next read will detect the change and reload.
    """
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
    """File-watcher / route hook — drop cache; lazy reload on next access."""
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        _cache.clear()
        _cache_loaded = False
        _cache_fingerprint = (0.0, 0)


register_cache_invalidator(_KIND, _invalidate)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_agents() -> list[Agent]:
    """Return all agents on disk."""
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda a: a.name.lower())


def get_agent(slug: str) -> Agent | None:
    """Return one agent by slug, or None if missing/malformed."""
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def load_agent_strict(slug: str) -> Agent:
    """Read agent fresh from disk, bypassing the cache, raising on error."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"agent '{slug}' not found at {path}")
    return _build_agent(slug, path, path.read_text())


def save_agent(slug: str, meta: dict[str, Any], body: str) -> Agent:
    """Write an agent .md and refresh the cache."""
    validate_slug(slug)
    require(meta, _REQUIRED)
    for field in _LIST_FIELDS:
        raw = meta.get(field)
        if raw is not None and (
            not isinstance(raw, list) or not all(isinstance(x, str) for x in raw)
        ):
            raise FrontmatterError(
                f"agent '{slug}' field '{field}' must be a list of strings"
            )
    path = slug_path(_KIND, slug)
    text = serialize_with_frontmatter(meta, body)
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return _build_agent(slug, path, text)


def save_agent_text(slug: str, text: str) -> Agent:
    """Write raw editor text verbatim after validating frontmatter."""
    validate_slug(slug)
    agent = _build_agent(slug, slug_path(_KIND, slug), text)
    agent.path.write_text(text)
    invalidate_caches(_KIND, slug)
    return agent


def read_text(slug: str) -> str:
    """Return the on-disk file contents for editor display."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"agent '{slug}' not found at {path}")
    return path.read_text()


def delete_agent(slug: str) -> bool:
    """Delete an agent file. Returns True if removed, False if absent."""
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True

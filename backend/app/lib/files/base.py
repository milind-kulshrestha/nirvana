"""Shared utilities for file-based config loaders.

Path-validates slugs against directory traversal, parses YAML frontmatter
with strict validation, and exposes a tiny cache-invalidation registry the
file watcher (and route handlers) call after writes.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

import yaml

logger = logging.getLogger(__name__)


NIRVANA_ROOT = Path.home() / ".nirvana"

FileKind = Literal[
    "agents", "skills", "custom-instructions", "mcp-servers", "research", "views"
]
KINDS: tuple[FileKind, ...] = (
    "agents",
    "skills",
    "custom-instructions",
    "mcp-servers",
    "research",
    "views",
)

# Slugs: lowercase letters, digits, hyphens. Must start with a letter,
# bounded length to avoid filesystem pathologies.
_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")


class SlugError(ValueError):
    """Slug failed validation (bad chars, traversal attempt, too long)."""


class FrontmatterError(ValueError):
    """Frontmatter is missing, malformed, or fails schema validation."""


def kind_root(kind: FileKind) -> Path:
    """Return the on-disk root for a file kind, creating it if missing."""
    p = NIRVANA_ROOT / kind
    p.mkdir(parents=True, exist_ok=True)
    return p


def validate_slug(slug: str) -> str:
    """Ensure ``slug`` is shell- and filesystem-safe. Returns the slug."""
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise SlugError(f"invalid slug {slug!r}: must match [a-z][a-z0-9-]{{0,63}}")
    return slug


def slug_path(kind: FileKind, slug: str) -> Path:
    """Return the canonical path for a slug under a kind, validated."""
    validate_slug(slug)
    root = kind_root(kind)
    # Skills live as <slug>/SKILL.md directories; others as flat files.
    if kind == "skills":
        return root / slug
    if kind in ("mcp-servers", "views"):
        return root / f"{slug}.json"
    return root / f"{slug}.md"


# ---------------------------------------------------------------------------
# Frontmatter parsing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrontmatterDoc:
    """Parsed markdown file with frontmatter."""

    frontmatter: dict[str, Any]
    body: str
    raw: str


_FM_DELIM = "---"


def parse_frontmatter(text: str) -> FrontmatterDoc:
    """Parse a markdown document with YAML frontmatter.

    Strict v1 contract: file must start with ``---\\n`` and contain a closing
    ``---`` on its own line. Anything else raises ``FrontmatterError`` — the
    plan calls for strict-on-save rather than silent acceptance.
    """
    if not text.startswith(_FM_DELIM):
        raise FrontmatterError("missing opening '---' frontmatter delimiter")

    # Strip leading delimiter line; expect a closing delimiter.
    stripped = text[len(_FM_DELIM) :]
    # Allow either '\n---\n' or '\r\n---\r\n'
    closing = None
    for sep in ("\n---\n", "\n---\r\n", "\r\n---\r\n", "\n---"):
        idx = stripped.find(sep)
        if idx != -1:
            closing = (idx, sep)
            break
    if closing is None:
        raise FrontmatterError("missing closing '---' frontmatter delimiter")

    yaml_block = stripped[: closing[0]].lstrip("\n").rstrip()
    body = stripped[closing[0] + len(closing[1]) :].lstrip("\n")

    try:
        meta = yaml.safe_load(yaml_block) if yaml_block.strip() else {}
    except yaml.YAMLError as exc:
        raise FrontmatterError(f"malformed YAML frontmatter: {exc}") from exc

    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        raise FrontmatterError("frontmatter must parse to a YAML mapping")

    return FrontmatterDoc(frontmatter=meta, body=body, raw=text)


def serialize_with_frontmatter(meta: dict[str, Any], body: str) -> str:
    """Serialize a (frontmatter, body) pair into a markdown document."""
    fm = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    body = body.rstrip()
    return f"---\n{fm}\n---\n\n{body}\n" if body else f"---\n{fm}\n---\n"


def require(meta: dict[str, Any], keys: tuple[str, ...]) -> None:
    """Raise ``FrontmatterError`` if any required key is missing/empty."""
    missing = [k for k in keys if not meta.get(k)]
    if missing:
        raise FrontmatterError(
            f"frontmatter missing required keys: {', '.join(missing)}"
        )


# ---------------------------------------------------------------------------
# Cache invalidation registry
# ---------------------------------------------------------------------------


_invalidators_lock = threading.Lock()
_invalidators: dict[FileKind, list[Callable[[str | None], None]]] = {
    k: [] for k in KINDS
}


# ---------------------------------------------------------------------------
# Directory fingerprint (lightweight watch via mtime)
# ---------------------------------------------------------------------------


def dir_fingerprint(root: Path) -> tuple[float, int]:
    """Cheap "did anything change?" signal for a kind root.

    Returns ``(max_mtime, count)`` across the directory's immediate children.
    Recursion is one level deep — enough to catch ``SKILL.md`` edits inside
    skill subdirs.
    """
    if not root.exists():
        return (0.0, 0)
    max_mtime = root.stat().st_mtime
    count = 0
    try:
        for entry in root.iterdir():
            count += 1
            try:
                st = entry.stat()
            except FileNotFoundError:
                continue
            if st.st_mtime > max_mtime:
                max_mtime = st.st_mtime
            if entry.is_dir():
                # Look for inner SKILL.md / referenced files.
                try:
                    for sub in entry.iterdir():
                        try:
                            sst = sub.stat()
                        except FileNotFoundError:
                            continue
                        if sst.st_mtime > max_mtime:
                            max_mtime = sst.st_mtime
                except OSError:
                    continue
    except OSError:
        pass
    return (max_mtime, count)


def register_cache_invalidator(
    kind: FileKind, fn: Callable[[str | None], None]
) -> None:
    """Register a callback that clears caches for a kind.

    The callback receives the affected slug, or ``None`` for a bulk reset.
    Called by the file watcher and the file CRUD routes after writes.
    """
    with _invalidators_lock:
        _invalidators[kind].append(fn)


def invalidate_caches(kind: FileKind, slug: str | None = None) -> None:
    """Run all registered invalidators for a kind (and optional slug)."""
    with _invalidators_lock:
        callbacks = list(_invalidators[kind])
    for cb in callbacks:
        try:
            cb(slug)
        except Exception:  # noqa: BLE001
            logger.exception("cache invalidator failed for kind=%s slug=%s", kind, slug)

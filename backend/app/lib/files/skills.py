"""Skill loader (``~/.nirvana/skills/<slug>/SKILL.md``).

A skill is a directory containing SKILL.md (frontmatter + markdown body) and
optional ``references/`` and ``scripts/`` subdirs. The body is loaded as a
prompt by the ``skill(slug)`` tool — there is no execution sandbox.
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

_KIND = "skills"
_REQUIRED = ("name", "description")


@dataclass(frozen=True)
class Skill:
    slug: str
    name: str
    description: str
    body: str
    dir: Path
    path: Path  # SKILL.md
    has_references: bool
    has_scripts: bool
    raw_frontmatter: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "body": self.body,
            "has_references": self.has_references,
            "has_scripts": self.has_scripts,
        }

    def catalog_entry(self) -> dict[str, str]:
        """Tiny entry the model sees in the persona-layer skill catalog."""
        return {"slug": self.slug, "description": self.description}


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, Skill] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _build(slug: str, skill_dir: Path) -> Skill:
    md_path = skill_dir / "SKILL.md"
    if not md_path.exists():
        raise FrontmatterError(f"skill '{slug}' missing SKILL.md")
    doc = parse_frontmatter(md_path.read_text())
    require(doc.frontmatter, _REQUIRED)
    return Skill(
        slug=slug,
        name=str(doc.frontmatter["name"]),
        description=str(doc.frontmatter["description"]),
        body=doc.body,
        dir=skill_dir,
        path=md_path,
        has_references=(skill_dir / "references").is_dir(),
        has_scripts=(skill_dir / "scripts").is_dir(),
        raw_frontmatter=dict(doc.frontmatter),
    )


def _scan_disk() -> dict[str, Skill]:
    root = kind_root(_KIND)
    found: dict[str, Skill] = {}
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        slug = entry.name
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping skill directory with invalid slug: %s", entry.name)
            continue
        try:
            found[slug] = _build(slug, entry)
        except FrontmatterError as exc:
            logger.warning("skipping malformed skill '%s': %s", slug, exc)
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


def list_skills() -> list[Skill]:
    _ensure_loaded()
    with _cache_lock:
        return sorted(_cache.values(), key=lambda s: s.name.lower())


def get_skill(slug: str) -> Skill | None:
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def load_strict(slug: str) -> Skill:
    skill_dir = slug_path(_KIND, slug)
    if not skill_dir.exists():
        raise FileNotFoundError(f"skill '{slug}' not found at {skill_dir}")
    return _build(slug, skill_dir)


def save_skill(slug: str, meta: dict[str, Any], body: str) -> Skill:
    validate_slug(slug)
    require(meta, _REQUIRED)
    skill_dir = slug_path(_KIND, slug)
    skill_dir.mkdir(parents=True, exist_ok=True)
    md_path = skill_dir / "SKILL.md"
    md_path.write_text(serialize_with_frontmatter(meta, body))
    invalidate_caches(_KIND, slug)
    return _build(slug, skill_dir)


def save_skill_text(slug: str, text: str) -> Skill:
    """Write raw editor text verbatim to SKILL.md after validating frontmatter."""
    validate_slug(slug)
    doc = parse_frontmatter(text)
    require(doc.frontmatter, _REQUIRED)
    skill_dir = slug_path(_KIND, slug)
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(text)
    invalidate_caches(_KIND, slug)
    return _build(slug, skill_dir)


def read_text(slug: str) -> str:
    skill_dir = slug_path(_KIND, slug)
    md_path = skill_dir / "SKILL.md"
    if not md_path.exists():
        raise FileNotFoundError(f"skill '{slug}' missing SKILL.md at {md_path}")
    return md_path.read_text()


def delete_skill(slug: str) -> bool:
    skill_dir = slug_path(_KIND, slug)
    if not skill_dir.exists():
        return False
    # Recursive removal — skills are self-contained directories.
    import shutil
    shutil.rmtree(skill_dir)
    invalidate_caches(_KIND, slug)
    return True


_SUBFILE_DIRS = frozenset({"references", "scripts", "templates"})


def _resolve_subfile(slug: str, rel_path: str) -> Path:
    """Resolve a safe path inside ``~/.nirvana/skills/<slug>/``.

    Allows ``SKILL.md`` or files under ``references/``, ``scripts/``,
    ``templates/`` (no traversal).
    """
    skill_dir = slug_path(_KIND, slug)
    if not skill_dir.is_dir():
        raise FileNotFoundError(f"skill '{slug}' not found")
    clean = (rel_path or "").strip().lstrip("/")
    if not clean:
        raise SlugError("subfile path is required")
    parts = Path(clean).parts
    if any(p in ("..", ".") for p in parts):
        raise SlugError("path traversal is not allowed")
    if clean != "SKILL.md" and (len(parts) < 2 or parts[0] not in _SUBFILE_DIRS):
        raise SlugError(
            "skill files must be SKILL.md or live under references/, scripts/, or templates/"
        )
    resolved_root = skill_dir.resolve()
    target = (skill_dir / Path(*parts)).resolve()
    if resolved_root not in target.parents:
        raise SlugError("path escapes skill directory")
    return target


def list_skill_tree(slug: str) -> list[dict[str, Any]]:
    """Return every file inside ``~/.nirvana/skills/<slug>/``."""
    skill_dir = slug_path(_KIND, slug)
    if not skill_dir.is_dir():
        raise FileNotFoundError(f"skill '{slug}' not found")
    items: list[dict[str, Any]] = []
    md = skill_dir / "SKILL.md"
    if md.is_file():
        items.append({"path": "SKILL.md", "folder": None, "name": "SKILL.md"})
    for sub in sorted(_SUBFILE_DIRS):
        sub_dir = skill_dir / sub
        if not sub_dir.is_dir():
            continue
        for entry in sorted(sub_dir.rglob("*")):
            if entry.is_file():
                rel = entry.relative_to(skill_dir).as_posix()
                items.append({"path": rel, "folder": sub, "name": entry.name})
    return items


def read_subfile(slug: str, rel_path: str) -> str:
    target = _resolve_subfile(slug, rel_path)
    if not target.is_file():
        raise FileNotFoundError(f"skills/{slug}/{rel_path} not found")
    return target.read_text()


def write_subfile(slug: str, rel_path: str, text: str) -> None:
    target = _resolve_subfile(slug, rel_path)
    if target.name == "SKILL.md" and target.parent == slug_path(_KIND, slug).resolve():
        save_skill_text(slug, text)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    invalidate_caches(_KIND, slug)


def delete_subfile(slug: str, rel_path: str) -> bool:
    target = _resolve_subfile(slug, rel_path)
    if target.name == "SKILL.md" and target.parent == slug_path(_KIND, slug).resolve():
        raise SlugError("Cannot delete SKILL.md directly — delete the entire skill instead")
    if not target.is_file():
        return False
    target.unlink()
    # Clean empty parent folder (references/, scripts/, templates/)
    parent = target.parent
    skill_root = slug_path(_KIND, slug).resolve()
    while parent != skill_root and parent.is_dir():
        try:
            next(parent.iterdir())
            break
        except StopIteration:
            parent.rmdir()
            parent = parent.parent
    invalidate_caches(_KIND, slug)
    return True


def get_skill_catalog() -> list[dict[str, str]]:
    """Compact `{slug, description}` list used by the persona-layer prompt."""
    return [s.catalog_entry() for s in list_skills()]

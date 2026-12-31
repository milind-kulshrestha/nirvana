"""First-boot seeder: copy starter content into ``~/.nirvana/``.

Behavior (per Agent Workspace plan, Phase 2):

* Copy any starter that's missing on disk. *Existing* files are never
  overwritten — the user owns their content from boot 1.
* Idempotent: running twice is a no-op on the second pass.
* Logged so we can audit what got created on first run.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from app.lib.files import base as _base
from app.lib.files.base import KINDS, FileKind

logger = logging.getLogger(__name__)

# backend/app/lib/files/seed.py → backend/data/starter_<kind>/
STARTER_ROOT = Path(__file__).resolve().parent.parent.parent.parent / "data"


def starter_dir(kind: FileKind) -> Path:
    return STARTER_ROOT / f"starter_{kind}"


def is_starter(kind: str, slug: str) -> bool:
    """Return True if ``kind/slug`` ships in ``backend/data/starter_<kind>``."""
    src = starter_dir(kind)  # type: ignore[arg-type]
    if not src.exists():
        return False
    for entry in src.iterdir():
        entry_slug = entry.stem if entry.is_file() else entry.name
        if entry_slug == slug:
            return True
    return False


def _deleted_starters() -> set[str]:
    from app.lib.config_manager import config_manager

    raw = config_manager.get("deleted_starters") or []
    return {str(x) for x in raw if isinstance(x, str)}


def record_deleted_starter(kind: str, slug: str) -> None:
    """Tombstone a deleted starter so boot-time seeding never resurrects it."""
    from app.lib.config_manager import config_manager

    key = f"{kind}/{slug}"
    deleted = _deleted_starters()
    if key not in deleted:
        deleted.add(key)
        config_manager.set("deleted_starters", sorted(deleted))


def clear_deleted_starters() -> None:
    """Clear all starter tombstones (called by explicit Reset Starters)."""
    from app.lib.config_manager import config_manager

    if config_manager.get("deleted_starters"):
        config_manager.set("deleted_starters", [])


def seed_kind(
    kind: FileKind, *, include_deleted: bool = False, overwrite: bool = False
) -> list[str]:
    """Copy starter files of one kind to ``~/.nirvana/<kind>``.

    Skips slugs tombstoned in ``deleted_starters`` unless ``include_deleted=True``.
    Skips existing files unless ``overwrite=True`` (explicit refresh to latest
    starter templates). Returns the slugs that were written.
    """
    src = starter_dir(kind)
    if not src.exists():
        return []
    dest = _base.NIRVANA_ROOT / kind
    dest.mkdir(parents=True, exist_ok=True)
    deleted = set() if include_deleted else _deleted_starters()

    created: list[str] = []
    for entry in src.iterdir():
        slug = entry.stem if entry.is_file() else entry.name
        if f"{kind}/{slug}" in deleted:
            continue
        target = dest / entry.name
        if target.exists():
            if not overwrite:
                continue
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        if entry.is_dir():
            shutil.copytree(entry, target)
        else:
            shutil.copy2(entry, target)
        created.append(slug)
    return created


# Non-FileKind starter dirs seeded the same way (e.g. briefing feeds config).
EXTRA_DIRS = ("briefing",)


def seed_all(
    *, include_deleted: bool = False, overwrite: bool = False
) -> dict[str, list[str]]:
    """Seed every kind. Returns ``{kind: [slugs_written]}``."""
    if include_deleted:
        clear_deleted_starters()
    _base.NIRVANA_ROOT.mkdir(parents=True, exist_ok=True)
    summary: dict[str, list[str]] = {}
    for kind in (*KINDS, *EXTRA_DIRS):
        created = seed_kind(
            kind, include_deleted=include_deleted, overwrite=overwrite
        )
        summary[kind] = created
        if created:
            logger.info("seeded %s: %s", kind, ", ".join(created))
    return summary

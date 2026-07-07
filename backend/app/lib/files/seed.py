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


def seed_kind(kind: FileKind) -> list[str]:
    """Copy missing starters of one kind to ``~/.nirvana/<kind>``.

    Returns the slugs that were newly created.
    """
    src = starter_dir(kind)
    if not src.exists():
        return []
    dest = _base.NIRVANA_ROOT / kind
    dest.mkdir(parents=True, exist_ok=True)

    created: list[str] = []
    for entry in src.iterdir():
        target = dest / entry.name
        if target.exists():
            continue
        if entry.is_dir():
            shutil.copytree(entry, target)
        else:
            shutil.copy2(entry, target)
        slug = entry.stem if entry.is_file() else entry.name
        created.append(slug)
    return created


# Non-FileKind starter dirs seeded the same way (e.g. briefing feeds config).
EXTRA_DIRS = ("briefing",)


def seed_all() -> dict[str, list[str]]:
    """Seed every kind. Returns ``{kind: [slugs_created]}``."""
    _base.NIRVANA_ROOT.mkdir(parents=True, exist_ok=True)
    summary: dict[str, list[str]] = {}
    for kind in (*KINDS, *EXTRA_DIRS):
        created = seed_kind(kind)
        summary[kind] = created
        if created:
            logger.info("seeded %s: %s", kind, ", ".join(created))
    return summary

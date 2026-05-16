"""One-shot legacy skill exporter (DB ``skills`` table → ``~/.nirvana/skills/``).

Run on every boot but gated by ``config.json::migrations_complete``. After
success the migration marker is written and subsequent boots short-circuit.

The DB ``skills`` table is *not* dropped here — that's left to a follow-up
release once we're confident nothing reads it.
"""
from __future__ import annotations

import logging
import re
from typing import Iterable

from sqlalchemy.orm import Session

from app.lib.config_manager import config_manager
from app.lib.files import skills as skills_lib
from app.lib.files.base import SlugError, validate_slug

logger = logging.getLogger(__name__)

MIGRATION_ID = "legacy_skills_to_filesystem_v1"


def _slugify(name: str) -> str:
    """Best-effort slugification of a DB skill name.

    DB skills only enforce unique-per-user names; the filesystem requires
    `[a-z][a-z0-9-]{0,63}`. Anything that doesn't fit gets transformed.
    """
    s = name.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if not s or not s[0].isalpha():
        s = "skill-" + s
    return s[:64]


def _is_complete() -> bool:
    done = config_manager.get("migrations_complete", []) or []
    return MIGRATION_ID in done


def _mark_complete() -> None:
    done = list(config_manager.get("migrations_complete", []) or [])
    if MIGRATION_ID not in done:
        done.append(MIGRATION_ID)
        config_manager.update({"migrations_complete": done})


def run(db: Session) -> dict[str, int]:
    """Export all DB ``Skill`` rows to filesystem if not yet migrated.

    Returns ``{exported, skipped, errors}`` for caller logging.
    """
    if _is_complete():
        return {"exported": 0, "skipped": 0, "errors": 0, "noop": 1}

    # Import lazily so this module doesn't pull SQLAlchemy at import-time.
    from app.models.skill import Skill

    exported = 0
    skipped = 0
    errors = 0

    rows: Iterable[Skill] = db.query(Skill).all()
    for row in rows:
        if not row.content:
            skipped += 1
            continue

        slug = _slugify(row.name)
        try:
            validate_slug(slug)
        except SlugError as exc:
            logger.warning("legacy skill %r → invalid slug %r: %s", row.name, slug, exc)
            errors += 1
            continue

        # Don't overwrite existing filesystem skills — user filesystem wins.
        if skills_lib.get_skill(slug) is not None:
            skipped += 1
            continue

        # Content may already be a full SKILL.md (frontmatter + body) — handle both.
        if row.content.lstrip().startswith("---"):
            try:
                from app.lib.files.base import parse_frontmatter
                doc = parse_frontmatter(row.content)
                meta = dict(doc.frontmatter)
                meta.setdefault("name", row.name)
                meta.setdefault("description", row.description or row.name)
                body = doc.body
            except Exception:  # noqa: BLE001
                meta = {"name": row.name, "description": row.description or row.name}
                body = row.content
        else:
            meta = {"name": row.name, "description": row.description or row.name}
            body = row.content

        try:
            skills_lib.save_skill(slug, meta, body)
            exported += 1
            logger.info("legacy skill exported: %s → %s", row.name, slug)
        except Exception as exc:  # noqa: BLE001
            logger.exception("legacy skill export failed for %r: %s", row.name, exc)
            errors += 1

    if errors == 0:
        _mark_complete()
    return {"exported": exported, "skipped": skipped, "errors": errors}

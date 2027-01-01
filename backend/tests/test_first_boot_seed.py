"""Tests for the first-boot starter seeder and legacy-skills migration.

Covers:
- Seeder copies missing starters and leaves existing files untouched.
- Idempotency: running twice produces no second-round inserts.
- Legacy-skills migration: DB rows → filesystem, marker set, idempotent rerun.
- Slugification: weird DB names → valid filesystem slugs.
- Existing filesystem skill wins over a legacy DB row with the same slug.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib import config_manager as cm_mod

    monkeypatch.setattr(cm_mod, "CONFIG_DIR", tmp_path / ".nirvana")
    monkeypatch.setattr(cm_mod, "CONFIG_PATH", tmp_path / ".nirvana" / "config.json")
    # Reset the singleton's cache to force a fresh load from our tmp path —
    # AND remember to restore after the test so we don't poison sibling tests
    # that depend on the host's real ~/.nirvana/config.json.
    saved_cache = dict(cm_mod.config_manager._cache)
    saved_loaded = cm_mod.config_manager._loaded
    cm_mod.config_manager._cache = {}
    cm_mod.config_manager._loaded = False

    from app.lib.files import agents, instructions, mcp_servers, research, skills, views

    for mod in (agents, instructions, mcp_servers, research, skills, views):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path

    cm_mod.config_manager._cache = saved_cache
    cm_mod.config_manager._loaded = saved_loaded


# ---------------------------------------------------------------------------
# Seeder
# ---------------------------------------------------------------------------


def test_seeder_copies_all_starters(tmp_home):
    from app.lib.files.seed import seed_all

    summary = seed_all()
    assert summary["agents"]
    assert summary["skills"]
    assert summary["custom-instructions"]
    assert summary["views"]
    # All starter agents land on disk
    for slug in (
        "general-analyst",
        "macro-strategist",
        "contrarian-bear",
        "deep-research",
        "quick-look",
        "artifact-builder",
    ):
        assert (tmp_home / ".nirvana" / "agents" / f"{slug}.md").exists()


def test_artifact_starters_load_through_strict_validators(tmp_home):
    """The artifact-substrate starters must parse via their kind loaders."""
    from app.lib.files import agents, skills, views
    from app.lib.files.seed import seed_all

    seed_all()

    builder = agents.load_agent_strict("artifact-builder")
    assert "view-authoring" in builder.default_skills

    for slug in ("view-authoring", "earnings-analysis", "empirical-research", "research-stock", "portfolio-risk", "alert-setup"):
        assert skills.load_strict(slug).body.strip()

    from app.lib.files import instructions

    assert instructions.load_strict("research-rigor").body.strip()

    deep = agents.load_agent_strict("deep-research")
    assert "empirical-research" in deep.default_skills
    assert "research-rigor" in deep.default_custom_instructions

    macro = agents.load_agent_strict("macro-strategist")
    assert "empirical-research" in macro.default_skills
    assert "research-rigor" in macro.default_custom_instructions

    example = views.load_strict("example-dashboard")
    assert example.title
    kinds = [b["kind"] for b in example.blocks]
    for kind in ("markdown", "quote_card", "chart", "metric_grid", "table"):
        assert kind in kinds


def test_seeder_idempotent(tmp_home):
    from app.lib.files.seed import seed_all

    first = seed_all()
    second = seed_all()
    assert any(first[k] for k in first)
    # Second pass adds nothing
    assert all(second[k] == [] for k in second)


def test_seeder_preserves_user_edits(tmp_home):
    """User edits to a starter must NOT be overwritten on next boot."""
    from app.lib.files.seed import seed_all

    seed_all()
    user_file = tmp_home / ".nirvana" / "agents" / "quick-look.md"
    custom = "---\nname: Quick Look\ndescription: my edited description\n---\nmy body"
    user_file.write_text(custom)

    seed_all()  # re-seed
    assert user_file.read_text() == custom


# ---------------------------------------------------------------------------
# Legacy skills migration
# ---------------------------------------------------------------------------


def _make_db():
    """Build a fresh in-memory SQLite DB with all tables."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base

    # Import models so their tables register on Base.metadata
    import app.models  # noqa: F401

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    return Session()


def test_legacy_migration_exports_db_rows():
    from app.lib.files import skills
    from app.lib.files.legacy_skills_migration import run
    from app.models.skill import Skill
    from app.models.user import User

    db = _make_db()
    u = User(email="x@y.z", password_hash="x")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(Skill(user_id=u.id, name="Old A", description="d", content="body A"))
    db.add(
        Skill(
            user_id=u.id,
            name="Old B",
            content="---\nname: Old B\ndescription: d\n---\nbody B",
        )
    )
    db.commit()

    result = run(db)
    assert result["exported"] == 2
    listed = [s.slug for s in skills.list_skills()]
    assert "old-a" in listed
    assert "old-b" in listed


def test_legacy_migration_idempotent():
    from app.lib.files.legacy_skills_migration import run
    from app.models.skill import Skill
    from app.models.user import User

    db = _make_db()
    u = User(email="x@y.z", password_hash="x")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(Skill(user_id=u.id, name="Once", content="hello"))
    db.commit()

    first = run(db)
    second = run(db)
    assert first["exported"] == 1
    assert second.get("noop") == 1


def test_legacy_migration_skips_existing_filesystem_slug(tmp_home):
    from app.lib.files import skills
    from app.lib.files.legacy_skills_migration import run
    from app.models.skill import Skill
    from app.models.user import User

    # Filesystem already has the slug
    skills.save_skill(
        "research",
        {"name": "FS Research", "description": "from disk"},
        "fs body",
    )

    db = _make_db()
    u = User(email="x@y.z", password_hash="x")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(Skill(user_id=u.id, name="Research", content="db body"))
    db.commit()

    result = run(db)
    assert result["exported"] == 0
    assert result["skipped"] == 1
    # Filesystem wins
    fs = skills.get_skill("research")
    assert fs is not None and fs.body.rstrip() == "fs body"


def test_legacy_migration_empty_content_skipped():
    from app.lib.files.legacy_skills_migration import run
    from app.models.skill import Skill
    from app.models.user import User

    db = _make_db()
    u = User(email="x@y.z", password_hash="x")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(Skill(user_id=u.id, name="Empty", content=None))
    db.commit()

    result = run(db)
    assert result["exported"] == 0
    assert result["skipped"] == 1


def test_legacy_migration_slugifies_weird_names():
    from app.lib.files import skills
    from app.lib.files.legacy_skills_migration import run, _slugify
    from app.models.skill import Skill
    from app.models.user import User

    # Direct slugifier checks
    assert _slugify("Hello World") == "hello-world"
    assert _slugify("  Multi   Spaces  ") == "multi-spaces"
    assert _slugify("123-digits-first").startswith("skill-")

    db = _make_db()
    u = User(email="x@y.z", password_hash="x")
    db.add(u)
    db.commit()
    db.refresh(u)
    db.add(Skill(user_id=u.id, name="Hello World!", content="hi"))
    db.commit()
    run(db)
    assert skills.get_skill("hello-world") is not None

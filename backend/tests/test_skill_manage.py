"""Tests for agent-authored skills, namespace protection, usage & curation (#129)."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.lib.agent import skill_manage as sm
from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.builtin_tools.workspace import handle_skill
from app.lib.agent.tool_protocol import ToolClassification, ToolContext
from app.lib.files import base as files_base
from app.lib.files import skills as skills_files


@pytest.fixture
def isolated_skills(tmp_path, monkeypatch):
    monkeypatch.setattr(files_base, "NIRVANA_ROOT", tmp_path)
    files_base.invalidate_caches("skills")
    # Seed a human-authored skill
    skills_files.save_skill(
        "research-stock",
        {"name": "Research Stock", "description": "Human starter skill"},
        "Follow the human checklist.",
    )
    yield tmp_path
    files_base.invalidate_caches("skills")


class TestSkillManageTool:
    def test_create_patch_write_file_and_archive_agent_skill(self, isolated_skills):
        ctx = ToolContext(db=None, user_id=1, conversation_id=1)

        # Create automatically namespaces under agent-<slug>
        r_create = asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "create",
                    "slug": "momentum-screen",
                    "name": "Momentum Screen",
                    "description": "Rank stocks by 6M return and 200DMA.",
                    "body": "Step 1: Fetch quotes.\nStep 2: Rank.",
                },
                ctx,
            )
        )
        assert r_create.error is None
        slug = r_create.output["slug"]
        assert slug == "agent-momentum-screen"

        # Immediately readable by the standard skill() tool and tracks usage
        loaded = asyncio.run(handle_skill({"skill": slug}, ctx))
        assert loaded.error is None
        assert "Step 1: Fetch quotes." in loaded.output

        usage = sm.get_skill_usage()
        assert usage[slug]["count"] == 1

        # Patch replaces text in body
        r_patch = asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "patch",
                    "slug": slug,
                    "old_text": "Step 2: Rank.",
                    "new_text": "Step 2: Rank by Sharpe.",
                },
                ctx,
            )
        )
        assert r_patch.error is None
        assert "Rank by Sharpe." in skills_files.get_skill(slug).body

        # Write auxiliary reference file
        r_file = asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "write_file",
                    "slug": slug,
                    "path": "references/factors.md",
                    "content": "# Factor definitions",
                },
                ctx,
            )
        )
        assert r_file.error is None
        assert (isolated_skills / "skills" / slug / "references" / "factors.md").is_file()

        # Archive hides from active catalog without deleting
        r_arch = asyncio.run(
            sm.handle_skill_manage({"op": "archive", "slug": slug}, ctx)
        )
        assert r_arch.error is None
        assert skills_files.get_skill(slug) is None
        assert (isolated_skills / "skills" / "_archived" / slug / "SKILL.md").is_file()

        # Unarchive restores it
        r_unarch = asyncio.run(
            sm.handle_skill_manage({"op": "unarchive", "slug": slug}, ctx)
        )
        assert r_unarch.error is None
        assert skills_files.get_skill(slug) is not None

    def test_human_authored_skills_are_untouchable(self, isolated_skills):
        ctx = ToolContext(db=None, user_id=1, conversation_id=1)

        for op, extra in [
            ("patch", {"old_text": "human", "new_text": "bot"}),
            ("archive", {}),
            ("pin", {}),
            ("write_file", {"path": "references/x.md", "content": "x"}),
            ("remove_file", {"path": "references/x.md"}),
        ]:
            res = asyncio.run(
                sm.handle_skill_manage({"op": op, "slug": "research-stock", **extra}, ctx)
            )
            assert res.is_error is True, f"op={op} must reject human skill"

        # Original human skill untouched
        assert skills_files.get_skill("research-stock").body.strip() == "Follow the human checklist."

    def test_write_file_blocks_path_traversal_and_outside_subdirs(self, isolated_skills):
        ctx = ToolContext(db=None, user_id=1, conversation_id=1)
        asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "create",
                    "slug": "safe-skill",
                    "name": "Safe",
                    "description": "d",
                    "body": "b",
                },
                ctx,
            )
        )
        bad1 = asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "write_file",
                    "slug": "agent-safe-skill",
                    "path": "../research-stock/SKILL.md",
                    "content": "pwn",
                },
                ctx,
            )
        )
        assert bad1.is_error is True

        bad2 = asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "write_file",
                    "slug": "agent-safe-skill",
                    "path": "SKILL.md",
                    "content": "overwrite",
                },
                ctx,
            )
        )
        assert bad2.is_error is True

    def test_curator_archives_stale_unpinned_agent_skills_only(self, isolated_skills):
        ctx = ToolContext(db=None, user_id=1, conversation_id=1)
        asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "create",
                    "slug": "stale-one",
                    "name": "Stale",
                    "description": "d",
                    "body": "b",
                },
                ctx,
            )
        )
        asyncio.run(
            sm.handle_skill_manage(
                {
                    "op": "create",
                    "slug": "pinned-one",
                    "name": "Pinned",
                    "description": "d",
                    "body": "b",
                },
                ctx,
            )
        )
        asyncio.run(
            sm.handle_skill_manage({"op": "pin", "slug": "agent-pinned-one"}, ctx)
        )

        future = datetime.now(timezone.utc) + timedelta(days=45)
        summary = sm.curate_agent_skills(stale_days=30, now=future)

        assert "agent-stale-one" in summary["archived"]
        assert "agent-pinned-one" not in summary["archived"]
        assert "research-stock" not in summary["archived"]
        assert skills_files.get_skill("agent-stale-one") is None
        assert skills_files.get_skill("agent-pinned-one") is not None
        assert skills_files.get_skill("research-stock") is not None

    def test_registered_in_builtin_registry_with_dynamic_classification(self):
        reg = build_builtin_registry()
        tool = reg.get("skill_manage")
        assert tool is not None
        assert tool.dynamic_classification is not None
        assert tool.dynamic_classification({"op": "usage"}) == ToolClassification.READ
        assert tool.dynamic_classification({"op": "create"}) == ToolClassification.WRITE

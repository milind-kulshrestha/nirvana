"""Tests for the file-based config loaders.

Covers:
- Frontmatter strict validation (rejects malformed YAML / missing keys).
- Slug validation (rejects traversal, bad chars, length).
- CRUD round-trip for every kind.
- mtime-based cache revalidation picks up external edits.
- Cache invalidator hook fires on writes.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp directory and reset caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # Patch the module-level NIRVANA_ROOT (already captured at import) so all
    # KIND_ROOTs resolve under the tmp home. Patching HOME alone isn't enough
    # because base.py grabbed Path.home() at import time.
    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    # Reset per-kind caches so each test sees a clean slate.
    from app.lib.files import agents, instructions, mcp_servers, skills

    for mod in (agents, instructions, mcp_servers, skills):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


# ---------------------------------------------------------------------------
# Frontmatter parser
# ---------------------------------------------------------------------------


def test_parse_frontmatter_strict_missing_open():
    from app.lib.files.base import FrontmatterError, parse_frontmatter

    with pytest.raises(FrontmatterError, match="missing opening"):
        parse_frontmatter("no frontmatter here")


def test_parse_frontmatter_strict_missing_close():
    from app.lib.files.base import FrontmatterError, parse_frontmatter

    with pytest.raises(FrontmatterError, match="missing closing"):
        parse_frontmatter("---\nname: foo\nno closing delim")


def test_parse_frontmatter_strict_malformed_yaml():
    from app.lib.files.base import FrontmatterError, parse_frontmatter

    bad = "---\nname: [unclosed\n---\nbody"
    with pytest.raises(FrontmatterError, match="malformed YAML"):
        parse_frontmatter(bad)


def test_parse_frontmatter_strict_non_mapping():
    from app.lib.files.base import FrontmatterError, parse_frontmatter

    bad = "---\n- just a list\n---\nbody"
    with pytest.raises(FrontmatterError, match="YAML mapping"):
        parse_frontmatter(bad)


def test_parse_frontmatter_happy():
    from app.lib.files.base import parse_frontmatter

    doc = parse_frontmatter("---\nname: foo\ndescription: bar\n---\nhello\n")
    assert doc.frontmatter == {"name": "foo", "description": "bar"}
    assert doc.body == "hello\n"


# ---------------------------------------------------------------------------
# Slug validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    ["", "../escape", "Foo", "foo_bar", "foo bar", "1leading-digit", "x" * 65],
)
def test_validate_slug_rejects(bad):
    from app.lib.files.base import SlugError, validate_slug

    with pytest.raises(SlugError):
        validate_slug(bad)


@pytest.mark.parametrize("good", ["a", "foo", "foo-bar", "macro-strategist", "x123"])
def test_validate_slug_accepts(good):
    from app.lib.files.base import validate_slug

    assert validate_slug(good) == good


# ---------------------------------------------------------------------------
# Agents CRUD
# ---------------------------------------------------------------------------


def test_agent_round_trip():
    from app.lib.files import agents

    saved = agents.save_agent(
        "macro-strategist",
        {"name": "Macro", "description": "Top-down lens"},
        "system prompt body",
    )
    assert saved.slug == "macro-strategist"
    assert saved.name == "Macro"
    assert saved.body.rstrip() == "system prompt body"

    fetched = agents.get_agent("macro-strategist")
    assert fetched is not None
    assert fetched.name == "Macro"

    listed = agents.list_agents()
    assert [a.slug for a in listed] == ["macro-strategist"]

    assert agents.delete_agent("macro-strategist") is True
    assert agents.get_agent("macro-strategist") is None
    assert agents.delete_agent("macro-strategist") is False


def test_agent_missing_required_field_raises():
    from app.lib.files import agents
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="missing required keys"):
        agents.save_agent("x", {"name": "x"}, "body")


def test_agent_bad_list_field_raises():
    from app.lib.files import agents
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="default_skills"):
        agents.save_agent(
            "x",
            {"name": "x", "description": "y", "default_skills": [1, 2]},
            "body",
        )


# ---------------------------------------------------------------------------
# Skills CRUD (directory-based)
# ---------------------------------------------------------------------------


def test_skill_creates_directory_and_skill_md(tmp_home):
    from app.lib.files import skills

    skills.save_skill(
        "research-stock",
        {"name": "Research", "description": "Deep dive"},
        "## Workflow\nDo things.",
    )
    nir = tmp_home / ".nirvana" / "skills" / "research-stock"
    assert nir.is_dir()
    assert (nir / "SKILL.md").exists()
    assert "Workflow" in (nir / "SKILL.md").read_text()


def test_skill_catalog_returns_slug_and_description():
    from app.lib.files import skills

    skills.save_skill("a", {"name": "A", "description": "desc-a"}, "")
    skills.save_skill("b", {"name": "B", "description": "desc-b"}, "")
    cat = skills.get_skill_catalog()
    assert {entry["slug"] for entry in cat} == {"a", "b"}
    assert {entry["description"] for entry in cat} == {"desc-a", "desc-b"}


def test_skill_delete_recursive(tmp_home):
    from app.lib.files import skills

    skills.save_skill("x", {"name": "X", "description": "x"}, "body")
    (tmp_home / ".nirvana" / "skills" / "x" / "references").mkdir()
    (tmp_home / ".nirvana" / "skills" / "x" / "references" / "note.md").write_text("note")
    assert skills.delete_skill("x") is True
    assert not (tmp_home / ".nirvana" / "skills" / "x").exists()


# ---------------------------------------------------------------------------
# MCP servers CRUD
# ---------------------------------------------------------------------------


def test_mcp_in_process_round_trip():
    from app.lib.files import mcp_servers

    mcp = mcp_servers.save_server(
        "yfinance",
        {
            "name": "yfinance",
            "description": "delayed quotes",
            "transport": "in-process",
            "module": "app.lib.mcp.builtins.yfinance",
            "is_builtin": True,
            "enabled": True,
        },
    )
    assert mcp.transport == "in-process"
    assert mcp.module == "app.lib.mcp.builtins.yfinance"
    assert mcp.is_builtin is True


def test_mcp_stdio_round_trip():
    from app.lib.files import mcp_servers

    mcp = mcp_servers.save_server(
        "git-mcp",
        {
            "name": "git",
            "description": "git operations",
            "transport": "stdio",
            "command": "uvx",
            "args": ["mcp-server-git"],
            "env": {"GIT_AUTHOR": "test"},
        },
    )
    assert mcp.transport == "stdio"
    assert mcp.command == "uvx"
    assert mcp.args == ["mcp-server-git"]
    assert mcp.env == {"GIT_AUTHOR": "test"}


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "x", "description": "y"},  # missing transport
        {"name": "x", "description": "y", "transport": "http"},  # unsupported
        {"name": "x", "description": "y", "transport": "in-process"},  # no module
        {"name": "x", "description": "y", "transport": "stdio"},  # no command
        {
            "name": "x",
            "description": "y",
            "transport": "stdio",
            "command": "uvx",
            "args": [1, 2],  # non-string args
        },
    ],
)
def test_mcp_invalid_payload_rejected(bad):
    from app.lib.files import mcp_servers
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError):
        mcp_servers.save_server("test-mcp", bad)


# ---------------------------------------------------------------------------
# Custom instructions
# ---------------------------------------------------------------------------


def test_instruction_round_trip():
    from app.lib.files import instructions

    saved = instructions.save_instruction(
        "show-citations",
        {"name": "Show citations", "description": "Cite sources"},
        "Always cite.",
    )
    assert saved.body.rstrip() == "Always cite."
    listed = instructions.list_instructions()
    assert [c.slug for c in listed] == ["show-citations"]


# ---------------------------------------------------------------------------
# mtime-based cache revalidation
# ---------------------------------------------------------------------------


def test_cache_picks_up_external_edits(tmp_home):
    from app.lib.files import agents
    from app.lib.files.base import kind_root

    # Write a file outside the loader (simulating Monaco / external edit).
    p = kind_root("agents") / "ext.md"
    p.write_text("---\nname: Ext\ndescription: external\n---\nbody1")

    fetched = agents.get_agent("ext")
    assert fetched is not None and fetched.name == "Ext"

    # External edit — body changes
    time.sleep(0.05)
    p.write_text("---\nname: ExtV2\ndescription: edited\n---\nbody2")

    refetched = agents.get_agent("ext")
    assert refetched is not None
    assert refetched.name == "ExtV2"

    # External delete
    p.unlink()
    assert agents.get_agent("ext") is None


def test_invalidator_hook_fires_on_save(monkeypatch):
    from app.lib.files import agents
    from app.lib.files.base import invalidate_caches, register_cache_invalidator

    seen: list[tuple] = []

    def hook(slug):
        seen.append(("agents", slug))

    register_cache_invalidator("agents", hook)

    agents.save_agent(
        "hooked", {"name": "H", "description": "h"}, "body"
    )
    assert ("agents", "hooked") in seen

    # Manual invalidation also fires the hook
    invalidate_caches("agents", None)
    assert ("agents", None) in seen


# ---------------------------------------------------------------------------
# Malformed file on disk is skipped, not crashed
# ---------------------------------------------------------------------------


def test_malformed_agent_file_skipped(tmp_home, caplog):
    from app.lib.files import agents
    from app.lib.files.base import kind_root

    (kind_root("agents") / "ok.md").write_text(
        "---\nname: OK\ndescription: y\n---\nbody"
    )
    (kind_root("agents") / "bad.md").write_text("not frontmatter at all")

    listed = agents.list_agents()
    assert [a.slug for a in listed] == ["ok"]

"""Tests for file-system config layer, skill subfile tree, deep delete cleanup,
starter tombstones, and dynamic agent harness pruning.
"""

from __future__ import annotations

import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def env_setup(tmp_path, monkeypatch):
    """Isolated ~/.nirvana + config_manager + in-memory SQLite DB."""
    monkeypatch.setenv("HOME", str(tmp_path))

    nirvana = tmp_path / ".nirvana"
    nirvana.mkdir()

    from app.lib import config_manager as cm_mod
    from app.lib.files import base as files_base

    monkeypatch.setattr(files_base, "NIRVANA_ROOT", nirvana)
    monkeypatch.setattr(cm_mod, "CONFIG_DIR", nirvana)
    monkeypatch.setattr(cm_mod, "CONFIG_PATH", nirvana / "config.json")
    cm_mod.config_manager._cache = {}
    cm_mod.config_manager._loaded = False

    from app.lib.files import agents, instructions, mcp_servers, research, skills, views

    for mod in (agents, instructions, mcp_servers, research, skills, views):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    from app.lib.providers import registry as prov_reg

    prov_reg.reset_registry()

    from app.database import Base
    from app.models.user import User

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    user = User(id=1, email="test@example.com", password_hash="x")
    db.add(user)
    db.commit()

    yield nirvana, db, user

    db.close()
    prov_reg.reset_registry()


@pytest.fixture
def client(env_setup):
    _nirvana, db, user = env_setup
    from app.database import get_db
    from app.routes import files as files_routes
    from app.routes.auth import get_current_user

    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.include_router(files_routes.router, prefix="/api/files")
    return TestClient(app)


# ---------------------------------------------------------------------------
# System Config Files (models, api-configs, financial-data, permissions, hooks)
# ---------------------------------------------------------------------------


def test_list_config_files_exposes_all_system_files(client):
    resp = client.get("/api/files/config")
    assert resp.status_code == 200
    slugs = {item["slug"] for item in resp.json()}
    assert {
        "models",
        "api-configs",
        "financial-data",
        "market-internals",
        "news-feeds",
        "permissions",
        "hooks",
        "heartbeat",
    }.issubset(slugs)


def test_models_config_disabling_model_removes_from_runnable_registry(client):
    from app.lib.agent.models import get_model_ids, get_model_registry

    raw = client.get("/api/files/config/models/raw").json()["text"]
    parsed = json.loads(raw)
    assert len(parsed["models"]) >= 2

    target_id = parsed["models"][1]["id"]
    parsed["models"][1]["enabled"] = False
    put = client.put(
        "/api/files/config/models/raw",
        json={"text": json.dumps(parsed, indent=2)},
    )
    assert put.status_code == 200
    assert target_id not in get_model_ids()
    assert any(m["id"] == target_id for m in get_model_registry(include_disabled=True))


def test_api_configs_preserves_masked_secret_on_save(client):
    from app.lib.config_manager import config_manager

    config_manager.update({"openrouter_api_key": "sk-or-secret-value-999"})

    raw = client.get("/api/files/config/api-configs/raw").json()["text"]
    parsed = json.loads(raw)
    assert parsed["llm_providers"]["openrouter_api_key"] == "sk-...999"

    # Change runtime setting without touching the masked secret placeholder
    parsed["runtime"]["refresh_interval_minutes"] = 30
    put = client.put(
        "/api/files/config/api-configs/raw",
        json={"text": json.dumps(parsed, indent=2)},
    )
    assert put.status_code == 200
    assert config_manager.get("openrouter_api_key") == "sk-or-secret-value-999"
    assert config_manager.get("refresh_interval_minutes") == 30


def test_financial_data_hierarchy_disables_provider_and_updates_ttl(client):
    from app.lib import market_data
    from app.lib.providers.registry import get_registry

    raw = client.get("/api/files/config/financial-data/raw").json()["text"]
    parsed = json.loads(raw)
    parsed["sources"]["yfinance"]["enabled"] = False
    parsed["sources"]["fred"]["enabled"] = False
    parsed["cache_ttls_seconds"]["quote"] = 120

    put = client.put(
        "/api/files/config/financial-data/raw",
        json={"text": json.dumps(parsed, indent=2)},
    )
    assert put.status_code == 200

    # Registry chain now excludes disabled yfinance
    assert get_registry().chain("quote") == []
    # FRED returns ProviderDisabled envelope
    fred_res = market_data.get_fred_series("DGS10")
    assert fred_res["data"] is None
    assert fred_res["meta"]["error_class"] == "ProviderDisabled"


def test_config_files_cannot_be_deleted_but_can_reset(client):
    from app.lib.config_manager import config_manager

    config_manager.update({"openrouter_api_key": "sk-or-keep-me-123"})
    assert client.delete("/api/files/config/models").status_code == 400

    reset = client.post("/api/files/config/api-configs/reset")
    assert reset.status_code == 200
    assert config_manager.get("openrouter_api_key") == "sk-or-keep-me-123"


# ---------------------------------------------------------------------------
# Skill Subfile Tree (SKILL.md + references/, scripts/, templates/)
# ---------------------------------------------------------------------------


def test_skill_subfile_tree_crud_and_traversal_guard(client):
    from app.lib.files import skills as skills_lib

    skills_lib.save_skill(
        "factor-lab",
        {"name": "Factor Lab", "description": "Factor testing"},
        "Run factor checks.",
    )

    create = client.post(
        "/api/files/skills/factor-lab/files/scripts/calc.py",
        json={"text": "print('ok')\n"},
    )
    assert create.status_code == 201

    tree = client.get("/api/files/skills/factor-lab/tree").json()
    paths = [item["path"] for item in tree]
    assert "SKILL.md" in paths
    assert "scripts/calc.py" in paths

    read = client.get("/api/files/skills/factor-lab/files/scripts/calc.py")
    assert read.status_code == 200
    assert read.json()["text"] == "print('ok')\n"

    # Cannot delete SKILL.md directly
    assert (
        client.delete("/api/files/skills/factor-lab/files/SKILL.md").status_code == 400
    )
    # Path traversal blocked (outside allowed subdirs)
    assert (
        client.get("/api/files/skills/factor-lab/files/evil.txt").status_code == 400
    )

    # Deleting auxiliary file succeeds
    assert (
        client.delete("/api/files/skills/factor-lab/files/scripts/calc.py").status_code
        == 204
    )
    tree_after = client.get("/api/files/skills/factor-lab/tree").json()
    assert [item["path"] for item in tree_after] == ["SKILL.md"]


# ---------------------------------------------------------------------------
# Deep Delete + Impact Preview + Starter Tombstone
# ---------------------------------------------------------------------------


def test_deep_delete_skill_cleans_agents_views_conversations_usage_and_tombstones(
    client, env_setup
):
    nirvana, db, user = env_setup
    from app.lib.agent.skill_manage import record_skill_usage
    from app.lib.files import agents as agents_lib
    from app.lib.files import seed as seed_lib
    from app.lib.files import skills as skills_lib
    from app.lib.files import views as views_lib
    from app.models.conversation import Conversation

    # Seed starter skill `research-stock`
    skills_lib.save_skill(
        "research-stock",
        {"name": "Research a stock", "description": "Deep stock research"},
        "Run a comprehensive single-name equity workup.",
    )
    skills_lib.write_subfile("research-stock", "references/checklist.md", "# Checklist\n")
    record_skill_usage("research-stock")

    agents_lib.save_agent(
        "analyst",
        {
            "name": "Analyst",
            "description": "Test",
            "default_skills": ["research-stock", "other-skill"],
        },
        "You are an analyst.",
    )
    views_lib.save_view(
        "weekly",
        {
            "schema_version": 1,
            "title": "Weekly",
            "blocks": [{"kind": "markdown", "content": "Hi"}],
            "workflow": {
                "prompt": "Run weekly",
                "agent_slug": "analyst",
                "skill_slugs": ["research-stock"],
            },
        },
    )
    conv = Conversation(
        user_id=user.id,
        agent_slug="analyst",
        skill_slugs=["research-stock", "other-skill"],
    )
    db.add(conv)
    db.commit()

    # Check impact preview before deleting — existing conversations are not modified
    impact = client.get("/api/files/skills/research-stock/impact")
    assert impact.status_code == 200
    body = impact.json()
    assert body["is_starter"] is True
    assert body["usage_entry"] is True
    assert any(f.endswith("references/checklist.md") for f in body["files"])
    assert [a["slug"] for a in body["referencing_agents"]] == ["analyst"]
    assert [v["slug"] for v in body["referencing_views"]] == ["weekly"]
    assert body["referencing_conversations"] == 0
    assert not any("pruned from the agent tool pool" in e for e in body["harness_effects"])

    # Perform deep delete
    resp = client.delete("/api/files/skills/research-stock")
    assert resp.status_code == 204
    assert skills_lib.get_skill("research-stock") is None

    # Agent/view definitions stripped for future runs; existing conversation preserved
    assert agents_lib.get_agent("analyst").default_skills == ["other-skill"]
    assert views_lib.get_view("weekly").workflow["skill_slugs"] == []
    db.refresh(conv)
    assert conv.skill_slugs == ["research-stock", "other-skill"]

    # Usage telemetry pruned
    usage = json.loads((nirvana / "skills" / "_usage.json").read_text())
    assert "research-stock" not in usage

    # Boot seeding must NOT resurrect tombstoned starter
    seed_lib.seed_kind("skills")
    assert skills_lib.get_skill("research-stock") is None

    # Explicit reset-starters DOES restore it
    seed_lib.seed_all(include_deleted=True)
    assert skills_lib.get_skill("research-stock") is not None


def test_deep_delete_mcp_cleans_permissions_hooks_and_pending_actions(client, env_setup):
    nirvana, db, user = env_setup
    from app.lib.config_manager import config_manager
    from app.lib.files import agents as agents_lib
    from app.lib.files import mcp_servers as mcp_lib
    from app.models.conversation import Conversation
    from app.models.pending_action import PendingAction

    mcp_lib.save_server(
        "broker",
        {
            "name": "Broker MCP",
            "description": "Broker tools",
            "transport": "stdio",
            "command": "uvx",
            "args": ["broker-mcp"],
            "enabled": True,
        },
    )
    agents_lib.save_agent(
        "trader",
        {
            "name": "Trader",
            "description": "Test",
            "default_mcp_servers": ["broker"],
        },
        "Trade safely.",
    )
    config_manager.update(
        {
            "permissions": {
                "allow": ["mcp__broker__quote", "stocks"],
                "deny": ["mcp__broker__order"],
            }
        }
    )
    (nirvana / "hooks.json").write_text(
        json.dumps(
            {
                "pre_tool_use": [
                    {"matcher": "mcp__broker__.*", "command": "echo block"},
                    {"matcher": "execute_python", "command": "echo ok"},
                ]
            }
        )
    )
    conv = Conversation(user_id=user.id, mcp_server_slugs=["broker"])
    db.add(conv)
    db.flush()
    pa = PendingAction(
        user_id=user.id,
        conversation_id=conv.id,
        action_type="mcp__broker__order",
        status="pending",
    )
    db.add(pa)
    db.commit()

    impact = client.get("/api/files/mcp-servers/broker/impact").json()
    assert len(impact["permission_rules"]) == 2
    assert impact["hook_rules"] == 1
    assert impact["pending_actions"] == 1

    assert client.delete("/api/files/mcp-servers/broker").status_code == 204
    assert agents_lib.get_agent("trader").default_mcp_servers == []
    perms = config_manager.get("permissions")
    assert perms["allow"] == ["stocks"]
    assert perms["deny"] == []
    hooks = json.loads((nirvana / "hooks.json").read_text())
    assert len(hooks["pre_tool_use"]) == 1
    assert hooks["pre_tool_use"][0]["matcher"] == "execute_python"
    db.refresh(pa)
    assert pa.status == "rejected"
    db.refresh(conv)
    assert conv.mcp_server_slugs is None


# ---------------------------------------------------------------------------
# Dynamic Harness Pruning
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_harness_keeps_skill_tool_permanent_and_scopes_mcp_servers(env_setup):
    _nirvana, db, user = env_setup
    from unittest.mock import AsyncMock, patch

    from app.lib.agent.builtin_tools import handle_skill
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult
    from app.lib.files import agents as agents_lib
    from app.lib.files import mcp_servers as mcp_lib
    from app.lib.files import skills as skills_lib
    from app.models.conversation import Conversation

    # Even with 0 skills on disk, `skill` stays permanently registered and
    # the framework `system` prompt layer stays cache-stable.
    agents_lib.save_agent(
        "clean-bot",
        {"name": "Clean Bot", "description": "Minimal", "default_skills": []},
        "Be minimal.",
    )
    mcp_lib.save_server(
        "alpha",
        {
            "name": "Alpha",
            "description": "A",
            "transport": "stdio",
            "command": "echo",
            "enabled": True,
        },
    )
    mcp_lib.save_server(
        "beta",
        {
            "name": "Beta",
            "description": "B",
            "transport": "stdio",
            "command": "echo",
            "enabled": True,
        },
    )
    conv = Conversation(
        user_id=user.id,
        agent_slug="clean-bot",
        skill_slugs=[],
        mcp_server_slugs=["alpha"],
    )
    db.add(conv)
    db.commit()

    agent_zero_skills = InvestmentAgent(user_id=user.id, db=db, conversation_id=conv.id)
    assert "skill" in agent_zero_skills.registry.names
    assert "- **skill**:" in agent_zero_skills.system_prompt
    system_part_before = dict(agent_zero_skills.system_prompt_parts)["system"]

    # Adding a skill on disk does not mutate the stable `system` layer prefix
    # or the existing conversation's scoped skill catalog.
    skills_lib.save_skill(
        "view-authoring",
        {"name": "View Authoring", "description": "Compose views"},
        "Build custom views.",
    )
    agent_after_add = InvestmentAgent(user_id=user.id, db=db, conversation_id=conv.id)
    assert "skill" in agent_after_add.registry.names
    assert dict(agent_after_add.system_prompt_parts)["system"] == system_part_before
    assert "Compose views" not in agent_after_add.system_prompt

    # Calling handle_skill directly with scoped ToolContext rejects unlisted skill
    res = await handle_skill({"skill": "view-authoring"}, agent_after_add.tool_context)
    assert res.is_error
    assert "not enabled" in res.error

    # MCP assembly scopes strictly to conversation.mcp_server_slugs (only "alpha")
    captured_servers = []

    async def fake_assemble(*, servers=None):
        captured_servers.extend(servers or [])
        return [
            Tool(
                name="mcp__alpha__ping",
                description="ping",
                input_schema={},
                classification=ToolClassification.WRITE,
                handler=AsyncMock(return_value=ToolResult(output="pong")),
            )
        ]

    with patch("app.lib.agent.harness.assemble_mcp_tools", side_effect=fake_assemble):
        await agent_after_add._assemble_tool_pool()

    assert [s.slug for s in captured_servers] == ["alpha"]
    assert "mcp__alpha__ping" in agent_after_add.registry.names

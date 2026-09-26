"""#302: OpenRouter is the default LLM path; stored registries are rewritten on boot."""

import json
from types import SimpleNamespace

import pytest

from app.lib import config_manager as cm_mod

OLD_SONNET = "anthropic/claude-sonnet-4-6"
NEW_SONNET = "openrouter/anthropic/claude-sonnet-4.6"
OLD_OPUS = "anthropic/claude-opus-4-6"
NEW_OPUS = "openrouter/anthropic/claude-opus-4.6"
REMOVED = "gemini/gemini-1.5-pro"
CUSTOM = {
    "id": "ollama/qwen3",
    "display_name": "Qwen3 local",
    "provider": "ollama",
    "config_key": "ollama_api_key",
    "base_url": "http://localhost:11434",
}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """Point config_manager at a throwaway config.json."""
    monkeypatch.setattr(cm_mod, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cm_mod, "CONFIG_PATH", tmp_path / "config.json")
    for k in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    cm_mod.config_manager.reload()
    yield cm_mod.config_manager
    cm_mod.config_manager.reload()


def _write(cfg, data):
    cm_mod.CONFIG_PATH.write_text(json.dumps(data))
    cfg.reload()


def _old_builtin_entry(model_id, provider="anthropic", key="anthropic_api_key"):
    return {
        "id": model_id,
        "display_name": model_id,
        "provider": provider,
        "config_key": key,
    }


def test_fresh_install_registry_and_default_are_openrouter(cfg):
    from app.lib.agent.models import (
        DEFAULT_MODEL,
        MEMORY_EXTRACTION_MODEL,
        get_model_registry,
    )

    reg = get_model_registry()
    assert reg and all(m["id"].startswith("openrouter/") for m in reg)
    assert all(m["provider"] == "openrouter" for m in reg)
    assert all(m["config_key"] == "openrouter_api_key" for m in reg)
    assert DEFAULT_MODEL.startswith("openrouter/")
    assert MEMORY_EXTRACTION_MODEL.startswith("openrouter/")
    assert cfg.get("default_model") == DEFAULT_MODEL
    assert DEFAULT_MODEL in {m["id"] for m in reg}


def test_rewrite_replaces_builtins_keeps_custom_and_is_idempotent(cfg):
    from app.lib.agent.models import _BUILTIN_REGISTRY, rewrite_stored_registry

    _write(
        cfg,
        {
            "model_registry": [
                _old_builtin_entry(OLD_SONNET),
                _old_builtin_entry(REMOVED, "google", "google_api_key"),
                CUSTOM,
            ],
            "default_model": OLD_OPUS,
        },
    )
    assert rewrite_stored_registry() is True

    ids = [m["id"] for m in cfg.get("model_registry")]
    assert OLD_SONNET not in ids and REMOVED not in ids
    assert NEW_SONNET in ids
    assert {m["id"] for m in _BUILTIN_REGISTRY} <= set(ids)
    assert CUSTOM in cfg.get("model_registry")
    assert cfg.get("default_model") == NEW_OPUS

    before = cm_mod.CONFIG_PATH.read_text()
    assert rewrite_stored_registry() is False
    assert cm_mod.CONFIG_PATH.read_text() == before


def test_rewrite_default_pointing_at_removed_id_falls_back(cfg):
    from app.lib.agent.models import DEFAULT_MODEL, rewrite_stored_registry

    _write(
        cfg,
        {"model_registry": [_old_builtin_entry(OLD_SONNET)], "default_model": REMOVED},
    )
    rewrite_stored_registry()
    assert cfg.get("default_model") == DEFAULT_MODEL


def test_removed_builtins_absent_from_new_registry():
    from app.lib.agent.models import _BUILTIN_REGISTRY, LEGACY_BUILTINS

    new_ids = {m["id"] for m in _BUILTIN_REGISTRY}
    for old_id, (mapped, _key) in LEGACY_BUILTINS.items():
        assert mapped is None or mapped in new_ids, old_id
    assert LEGACY_BUILTINS[REMOVED][0] is None


def test_legacy_conversation_runs_with_only_openrouter_env_key(cfg, monkeypatch):
    from app.lib.agent.harness import _get_api_key_for_model, resolve_model
    from app.lib.agent.models import get_model_registry

    get_model_registry()  # seed fresh registry
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")

    conv = SimpleNamespace(model=OLD_OPUS, agent_slug=None)
    model = resolve_model(conv)
    assert model == NEW_OPUS
    assert _get_api_key_for_model(model) == "sk-or-test"


def test_legacy_conversation_keeps_direct_id_when_direct_key_present(cfg, monkeypatch):
    from app.lib.agent.harness import _get_api_key_for_model, resolve_model

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-direct")
    conv = SimpleNamespace(model=OLD_OPUS, agent_slug=None)
    model = resolve_model(conv)
    assert model == OLD_OPUS
    assert _get_api_key_for_model(model) == "sk-ant-direct"


def test_removed_id_conversation_without_direct_key_uses_default(cfg):
    from app.lib.agent.harness import resolve_model
    from app.lib.agent.models import DEFAULT_MODEL

    assert (
        resolve_model(SimpleNamespace(model=REMOVED, agent_slug=None)) == DEFAULT_MODEL
    )


def test_removed_id_conversation_with_direct_key_runs_direct(cfg, monkeypatch):
    from app.lib.agent.harness import resolve_model

    monkeypatch.setenv("GOOGLE_API_KEY", "g-key")
    assert resolve_model(SimpleNamespace(model=REMOVED, agent_slug=None)) == REMOVED


def test_openrouter_cost_is_non_null():
    from app.lib.agent.models import DEFAULT_MODEL, cost_per_token

    prompt_cost, completion_cost = cost_per_token(
        model=DEFAULT_MODEL, prompt_tokens=1000, completion_tokens=1000
    )
    assert prompt_cost and completion_cost


def test_cost_falls_back_to_stripped_id(monkeypatch):
    import litellm

    from app.lib.agent.models import cost_per_token

    calls = []

    def fake(model, prompt_tokens, completion_tokens):
        calls.append(model)
        if model.startswith("openrouter/"):
            raise ValueError("not mapped")
        return (0.1, 0.2)

    monkeypatch.setattr(litellm, "cost_per_token", fake)
    assert cost_per_token(
        model="openrouter/x/y", prompt_tokens=1, completion_tokens=1
    ) == (0.1, 0.2)
    assert calls == ["openrouter/x/y", "x/y"]

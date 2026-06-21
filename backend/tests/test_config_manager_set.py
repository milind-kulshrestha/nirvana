"""Tests for ConfigManager.set — arbitrary namespaced keys (e.g. markers)."""

from app.lib.config_manager import ConfigManager


def test_set_persists_arbitrary_namespaced_key(tmp_path, monkeypatch):
    """set() stores any key (not just DEFAULT_CONFIG keys) and round-trips it."""
    import app.lib.config_manager as cm_module

    cfg_path = tmp_path / "config.json"
    monkeypatch.setattr(cm_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cm_module, "CONFIG_PATH", cfg_path)

    cm = ConfigManager()
    cm.set("calendar.last_refreshed", "2026-07-15T00:00:00Z")

    assert cm.get("calendar.last_refreshed") == "2026-07-15T00:00:00Z"
    # Survives a reload from disk.
    cm.reload()
    assert cm.get("calendar.last_refreshed") == "2026-07-15T00:00:00Z"


def test_set_overwrites_existing_value(tmp_path, monkeypatch):
    import app.lib.config_manager as cm_module

    monkeypatch.setattr(cm_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cm_module, "CONFIG_PATH", tmp_path / "config.json")

    cm = ConfigManager()
    cm.set("calendar.last_refreshed", "old")
    cm.set("calendar.last_refreshed", "new")
    assert cm.get("calendar.last_refreshed") == "new"

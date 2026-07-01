"""The alerts alembic migration applies cleanly on SQLite (issue #77)."""

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))


def test_upgrade_head_creates_alerts(tmp_path, monkeypatch):
    db_file = tmp_path / "migrate.db"
    url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", url)

    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)

    # Stamp past the pre-existing chain gap (see test_calendar_migration) and
    # verify only the alerts migration applies cleanly.
    command.stamp(cfg, "d5b2c3a4e6f7")
    command.upgrade(cfg, "head")

    insp = inspect(create_engine(url))
    assert "alerts" in insp.get_table_names()

    cols = {c["name"] for c in insp.get_columns("alerts")}
    assert {
        "id",
        "user_id",
        "symbol",
        "condition_type",
        "params",
        "repeat",
        "status",
        "message",
        "last_triggered_at",
        "created_at",
    } <= cols

    index_cols = {tuple(ix["column_names"]) for ix in insp.get_indexes("alerts")}
    assert ("user_id",) in index_cols

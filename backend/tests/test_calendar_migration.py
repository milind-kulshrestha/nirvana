"""The calendar_events alembic migration applies cleanly on SQLite."""

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))


def test_upgrade_head_creates_calendar_events(tmp_path, monkeypatch):
    db_file = tmp_path / "migrate.db"
    url = f"sqlite:///{db_file}"
    # env.py reads settings.DATABASE_URL, which honours DATABASE_URL env.
    monkeypatch.setenv("DATABASE_URL", url)

    # Build Config WITHOUT the .ini file: env.py only calls fileConfig() when
    # config_file_name is set, and fileConfig disables existing loggers
    # process-wide — which would pollute logging-assertion tests that run later.
    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)

    # The pre-existing migration chain has an unrelated gap (it ALTERs
    # portfolio_positions without a create-table migration), so we stamp past
    # it and verify only the calendar_events migration applies cleanly — it has
    # no foreign keys and stands alone.
    command.stamp(cfg, "c4a1f2d3e5b6")
    command.upgrade(cfg, "head")

    insp = inspect(create_engine(url))
    assert "calendar_events" in insp.get_table_names()

    cols = {c["name"] for c in insp.get_columns("calendar_events")}
    assert {
        "id",
        "event_type",
        "title",
        "event_date",
        "event_time",
        "ticker",
        "importance",
        "source",
        "meta_json",
        "created_at",
        "updated_at",
    } <= cols

    index_cols = {
        tuple(ix["column_names"]) for ix in insp.get_indexes("calendar_events")
    }
    assert ("event_date",) in index_cols
    assert ("event_type",) in index_cols
    assert ("ticker",) in index_cols

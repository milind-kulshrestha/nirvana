"""Tests for `database.ensure_sqlite_columns`.

Existing desktop installs predate the Phase 2 composition columns. SQLAlchemy's
`create_all()` doesn't ALTER existing tables, so without the patcher these
installs would raise `OperationalError: no such column` on the first query
touching a new column. The patcher walks model metadata and adds missing
nullable columns idempotently.
"""
import os
import sqlite3
import tempfile

import pytest
from sqlalchemy import create_engine

from app.database import Base, ensure_sqlite_columns
# Importing the models registers them on Base.metadata.
from app.models import (  # noqa: F401
    User, Watchlist, WatchlistItem, Conversation,
    Message, MemoryFact, PendingAction, Skill, EtfCustomSymbol,
    PortfolioPosition, StateLog,
)


@pytest.fixture
def tmp_db_path():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    yield tmp.name
    try:
        os.unlink(tmp.name)
    except OSError:
        pass


@pytest.fixture
def tmp_engine(tmp_db_path):
    eng = create_engine(
        f"sqlite:///{tmp_db_path}",
        connect_args={"check_same_thread": False},
    )
    yield eng
    eng.dispose()


def _seed_legacy_conversations(path: str) -> None:
    """Create a pre-Phase-2 conversations table with one existing row."""
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            email VARCHAR(255) NOT NULL
        );
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY,
            user_id INTEGER REFERENCES users(id),
            title VARCHAR(255),
            created_at DATETIME,
            updated_at DATETIME,
            session_memory JSON
        );
        INSERT INTO users (id, email) VALUES (1, 'legacy@nirvana.app');
        INSERT INTO conversations (id, user_id, title)
        VALUES (1, 1, 'pre-existing chat');
        """
    )
    con.commit()
    con.close()


def _columns(path: str, table: str) -> list[str]:
    con = sqlite3.connect(path)
    cols = [row[1] for row in con.execute(f"PRAGMA table_info({table})").fetchall()]
    con.close()
    return cols


def test_adds_missing_composition_columns_to_existing_table(tmp_db_path, tmp_engine):
    _seed_legacy_conversations(tmp_db_path)

    Base.metadata.create_all(bind=tmp_engine)
    ensure_sqlite_columns(tmp_engine)

    cols = set(_columns(tmp_db_path, "conversations"))
    assert {"agent_slug", "skill_slugs", "mcp_server_slugs",
            "custom_instruction_slugs", "model"}.issubset(cols)


def test_preserves_existing_rows(tmp_db_path, tmp_engine):
    _seed_legacy_conversations(tmp_db_path)

    Base.metadata.create_all(bind=tmp_engine)
    ensure_sqlite_columns(tmp_engine)

    con = sqlite3.connect(tmp_db_path)
    row = con.execute(
        "SELECT id, title, agent_slug FROM conversations WHERE id = 1"
    ).fetchone()
    con.close()
    assert row == (1, "pre-existing chat", None)


def test_is_idempotent(tmp_db_path, tmp_engine):
    _seed_legacy_conversations(tmp_db_path)

    Base.metadata.create_all(bind=tmp_engine)
    ensure_sqlite_columns(tmp_engine)
    # Second call must not raise nor duplicate columns.
    ensure_sqlite_columns(tmp_engine)

    cols = _columns(tmp_db_path, "conversations")
    assert len(cols) == len(set(cols))
    assert "agent_slug" in cols


def test_fresh_db_gets_full_schema(tmp_db_path, tmp_engine):
    # No legacy seed — start from an empty file.
    Base.metadata.create_all(bind=tmp_engine)
    ensure_sqlite_columns(tmp_engine)

    cols = set(_columns(tmp_db_path, "conversations"))
    assert {"id", "user_id", "title", "agent_slug", "model"}.issubset(cols)


def test_no_op_on_non_sqlite_dialect():
    """Patcher must early-exit for non-SQLite dialects (Postgres uses Alembic)."""
    class FakeDialect:
        name = "postgresql"

    class FakeEngine:
        dialect = FakeDialect()

        def begin(self):  # pragma: no cover - should not be called
            raise AssertionError("ensure_sqlite_columns must not touch non-SQLite engines")

    ensure_sqlite_columns(FakeEngine())  # must not raise

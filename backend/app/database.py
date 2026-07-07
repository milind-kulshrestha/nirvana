"""Database configuration and session management."""

import os
from sqlalchemy import create_engine, event
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

from app.config import settings

# Ensure ~/.nirvana directory exists for SQLite
if settings.is_sqlite:
    db_dir = os.path.join(os.path.expanduser("~"), ".nirvana")
    os.makedirs(db_dir, exist_ok=True)

# Create database engine with appropriate args
engine_kwargs = {"echo": settings.DEBUG}
if settings.is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(settings.DATABASE_URL, **engine_kwargs)

# Enable WAL mode and foreign keys for SQLite
if settings.is_sqlite:

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# Create SessionLocal class
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create Base class for models
Base = declarative_base()


def init_db():
    """Create all tables (used in SQLite / single-user mode instead of Alembic)."""
    from app.models import (
        User,
        Watchlist,
        WatchlistItem,
        Conversation,
        Message,
        MemoryFact,
        PendingAction,
        Skill,
        EtfCustomSymbol,
        PortfolioPosition,
        StateLog,
        CalendarEvent,
        Alert,
        BriefingRun,
        Signal,
        NewsItem,
    )

    Base.metadata.create_all(bind=engine)
    ensure_sqlite_columns(engine)


def ensure_sqlite_columns(target_engine):
    """Add nullable columns missing from existing tables (SQLite only).

    `create_all()` creates missing tables but never alters existing ones, so
    existing desktop installs would silently lose newly-added columns. Since
    SQLite mode skips Alembic, we patch the gap here: walk the declared model
    metadata, diff against `PRAGMA table_info`, and `ALTER TABLE … ADD COLUMN`
    for each missing nullable column. Non-nullable adds are skipped — they need
    a default + an explicit migration.
    """
    if target_engine.dialect.name != "sqlite":
        return

    from sqlalchemy import inspect

    insp = inspect(target_engine)
    existing_tables = set(insp.get_table_names())

    added: list[str] = []
    with target_engine.begin() as conn:
        for table in Base.metadata.tables.values():
            if table.name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing_cols:
                    continue
                if (
                    not col.nullable
                    and col.server_default is None
                    and col.default is None
                ):
                    print(
                        f"⚠ Skipping non-nullable column add: {table.name}.{col.name} "
                        "(needs explicit migration with a default)"
                    )
                    continue
                col_type = col.type.compile(dialect=target_engine.dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}'
                )
                added.append(f"{table.name}.{col.name}")
    if added:
        print(f"✓ Added missing columns: {', '.join(added)}")


def get_db():
    """Dependency for getting database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

"""Add calendar_events table

Cache for the calendar dashboard — macro releases (FRED), earnings (yfinance +
Nasdaq enrichment), and corporate events (dividends/IPOs/splits from Nasdaq).
Natural key (event_type, title, event_date, ticker) makes the daily refresh
idempotent. See issue #37.

Revision ID: d5b2c3a4e6f7
Revises: c4a1f2d3e5b6
Create Date: 2026-06-20 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5b2c3a4e6f7"
down_revision: Union[str, None] = "c4a1f2d3e5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_time", sa.String(length=10), nullable=True),
        sa.Column("ticker", sa.String(length=20), nullable=True),
        sa.Column("importance", sa.String(length=10), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("meta_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_type", "title", "event_date", "ticker", name="uq_calendar_event"
        ),
    )
    op.create_index("idx_calendar_date", "calendar_events", ["event_date"])
    op.create_index("idx_calendar_type", "calendar_events", ["event_type"])
    op.create_index("idx_calendar_ticker", "calendar_events", ["ticker"])


def downgrade() -> None:
    op.drop_index("idx_calendar_ticker", table_name="calendar_events")
    op.drop_index("idx_calendar_type", table_name="calendar_events")
    op.drop_index("idx_calendar_date", table_name="calendar_events")
    op.drop_table("calendar_events")

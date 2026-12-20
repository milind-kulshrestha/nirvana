"""Add inbox_items table and alert on_trigger columns.

Brings Postgres/Alembic schema in sync with the autonomous companion models:
- inbox_items table (InboxItem)
- alerts.on_trigger, alerts.on_trigger_prompt, alerts.on_trigger_view_slug

Revision ID: a4c9d5e6f7b8
Revises: f3b8c4d5e6a7
Create Date: 2026-12-20 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4c9d5e6f7b8"
down_revision: Union[str, None] = "f3b8c4d5e6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inbox_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("symbol", sa.String(length=40), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="unread"),
        sa.Column("alert_id", sa.Integer(), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("view_slug", sa.String(length=120), nullable=True),
        sa.Column("meta_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_inbox_items_user_id", "inbox_items", ["user_id"])
    op.create_index("ix_inbox_items_kind", "inbox_items", ["kind"])
    op.create_index("ix_inbox_items_symbol", "inbox_items", ["symbol"])
    op.create_index("ix_inbox_items_status", "inbox_items", ["status"])
    op.create_index("ix_inbox_items_created_at", "inbox_items", ["created_at"])

    op.add_column(
        "alerts",
        sa.Column("on_trigger", sa.String(length=20), nullable=True, server_default="notify"),
    )
    op.add_column(
        "alerts",
        sa.Column("on_trigger_prompt", sa.String(), nullable=True),
    )
    op.add_column(
        "alerts",
        sa.Column("on_trigger_view_slug", sa.String(length=120), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("alerts", "on_trigger_view_slug")
    op.drop_column("alerts", "on_trigger_prompt")
    op.drop_column("alerts", "on_trigger")

    op.drop_index("ix_inbox_items_created_at", table_name="inbox_items")
    op.drop_index("ix_inbox_items_status", table_name="inbox_items")
    op.drop_index("ix_inbox_items_symbol", table_name="inbox_items")
    op.drop_index("ix_inbox_items_kind", table_name="inbox_items")
    op.drop_index("ix_inbox_items_user_id", table_name="inbox_items")
    op.drop_table("inbox_items")

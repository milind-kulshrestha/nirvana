"""Add state log trigger provenance

Revision ID: d1f6a2b3c4e5
Revises: c9e5a3b6d4f0
Create Date: 2026-08-16 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d1f6a2b3c4e5"
down_revision: Union[str, None] = "c9e5a3b6d4f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "state_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("action_type", sa.String(length=80), nullable=False),
        sa.Column("before_json", sa.JSON(), nullable=True),
        sa.Column("after_json", sa.JSON(), nullable=True),
        sa.Column("applied_at", sa.DateTime(), nullable=False),
        sa.Column("pending_action_id", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("trigger", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_state_log_conversation_id"), "state_log", ["conversation_id"])
    op.create_index(op.f("ix_state_log_user_id"), "state_log", ["user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_state_log_user_id"), table_name="state_log")
    op.drop_index(op.f("ix_state_log_conversation_id"), table_name="state_log")
    op.drop_table("state_log")

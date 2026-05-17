"""Add live composition columns to conversations

Adds agent_slug, skill_slugs, mcp_server_slugs, custom_instruction_slugs, model
nullable columns referenced by the Agent Workspace plan (2026-05-05).

Revision ID: b7f3e8a1d2c4
Revises: e4889cd8305d
Create Date: 2026-05-11 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7f3e8a1d2c4"
down_revision: Union[str, None] = "e4889cd8305d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(sa.Column("agent_slug", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("skill_slugs", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("mcp_server_slugs", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("custom_instruction_slugs", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("model", sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_column("model")
        batch_op.drop_column("custom_instruction_slugs")
        batch_op.drop_column("mcp_server_slugs")
        batch_op.drop_column("skill_slugs")
        batch_op.drop_column("agent_slug")

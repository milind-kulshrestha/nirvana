"""Add news_items.source_tier + published_missing

Feed source tiering and the false-freshness guard (issue #182). Both columns
carry server defaults so existing rows backfill to tier 3 / dated.

Revision ID: e2a7b3c4d5f6
Revises: d1f6a2b3c4e5
Create Date: 2026-09-25 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2a7b3c4d5f6"
down_revision: Union[str, None] = "d1f6a2b3c4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "news_items",
        sa.Column("source_tier", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "news_items",
        sa.Column(
            "published_missing",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("news_items", "published_missing")
    op.drop_column("news_items", "source_tier")

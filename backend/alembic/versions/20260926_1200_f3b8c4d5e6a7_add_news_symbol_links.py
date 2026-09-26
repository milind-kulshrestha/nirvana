"""Add news_symbol_links

Deterministic news <-> holdings links (issue #183): one row per (news item,
symbol), unique-guarded so re-linking is idempotent.

Revision ID: f3b8c4d5e6a7
Revises: e2a7b3c4d5f6
Create Date: 2026-09-25 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3b8c4d5e6a7"
down_revision: Union[str, None] = "e2a7b3c4d5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "news_symbol_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("news_item_id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("match_kind", sa.String(length=10), nullable=False),
        sa.Column("matched_text", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(
            ["news_item_id"], ["news_items.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("news_item_id", "symbol"),
    )
    op.create_index(
        "ix_news_symbol_links_news_item_id", "news_symbol_links", ["news_item_id"]
    )
    op.create_index("ix_news_symbol_links_symbol", "news_symbol_links", ["symbol"])


def downgrade() -> None:
    op.drop_index("ix_news_symbol_links_symbol", table_name="news_symbol_links")
    op.drop_index("ix_news_symbol_links_news_item_id", table_name="news_symbol_links")
    op.drop_table("news_symbol_links")

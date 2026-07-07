"""Add briefing tables

Daily market-intelligence briefing pipeline (issue #98): briefing_runs (one
run per user per day, unique-guarded), signals (persistent signal memory with
outcome columns reserved for the LEARN pass), news_items (staged RSS input
deduped on guid_hash).

Revision ID: b8d4f2a5c3e9
Revises: a7c3e1f4b2d8
Create Date: 2026-07-06 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b8d4f2a5c3e9"
down_revision: Union[str, None] = "a7c3e1f4b2d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "briefing_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("view_slug", sa.String(length=80), nullable=False),
        sa.Column("news_count", sa.Integer(), nullable=True),
        sa.Column("signal_count", sa.Integer(), nullable=True),
        sa.Column("shortlist_count", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "run_date"),
    )
    op.create_index("ix_briefing_runs_user_id", "briefing_runs", ["user_id"])
    op.create_index("ix_briefing_runs_run_date", "briefing_runs", ["run_date"])

    op.create_table(
        "signals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("subject", sa.String(length=80), nullable=False),
        sa.Column("subject_type", sa.String(length=10), nullable=False),
        sa.Column("signal_type", sa.String(length=40), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("source_name", sa.String(length=120), nullable=True),
        sa.Column("source_url", sa.String(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("why_now", sa.Text(), nullable=True),
        sa.Column("recommended_move", sa.String(length=20), nullable=True),
        sa.Column("included_in_briefing", sa.Boolean(), nullable=False),
        sa.Column("outcome_note", sa.Text(), nullable=True),
        sa.Column("outcome_score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["briefing_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_signals_user_id", "signals", ["user_id"])
    op.create_index("ix_signals_run_id", "signals", ["run_id"])
    op.create_index("ix_signals_run_date", "signals", ["run_date"])
    op.create_index("ix_signals_subject", "signals", ["subject"])

    op.create_table(
        "news_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("guid_hash", sa.String(length=64), nullable=False),
        sa.Column("feed_name", sa.String(length=120), nullable=False),
        sa.Column("feed_url", sa.String(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("link", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_news_items_guid_hash", "news_items", ["guid_hash"], unique=True)


def downgrade() -> None:
    op.drop_table("news_items")
    op.drop_table("signals")
    op.drop_table("briefing_runs")

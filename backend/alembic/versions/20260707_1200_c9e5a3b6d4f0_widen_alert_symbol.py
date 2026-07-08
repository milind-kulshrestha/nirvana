"""Widen alerts.symbol to 80 chars

Prediction-market alert symbols are platform-prefixed (PM:<id> / KX:<ticker>,
issue #142) and Kalshi tickers overflow the original String(20) on Postgres.
SQLite ignores VARCHAR length, so this is a no-op there (batch mode would
rebuild the table and require reflecting the users FK).

Revision ID: c9e5a3b6d4f0
Revises: b8d4f2a5c3e9
Create Date: 2026-07-07 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9e5a3b6d4f0"
down_revision: Union[str, None] = "b8d4f2a5c3e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.alter_column(
        "alerts",
        "symbol",
        existing_type=sa.String(length=20),
        type_=sa.String(length=80),
        existing_nullable=False,
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.alter_column(
        "alerts",
        "symbol",
        existing_type=sa.String(length=80),
        type_=sa.String(length=20),
        existing_nullable=False,
    )

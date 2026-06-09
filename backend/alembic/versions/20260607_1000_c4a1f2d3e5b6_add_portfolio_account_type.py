"""Add account_type to portfolio_positions

Adds a nullable account_type column derived from the account name at import
(Roth IRA / Traditional IRA / 401(k) / Individual / ...) with a user override.
See issue #17.

Revision ID: c4a1f2d3e5b6
Revises: b7f3e8a1d2c4
Create Date: 2026-06-07 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4a1f2d3e5b6"
down_revision: Union[str, None] = "b7f3e8a1d2c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("portfolio_positions") as batch_op:
        batch_op.add_column(sa.Column("account_type", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("portfolio_positions") as batch_op:
        batch_op.drop_column("account_type")

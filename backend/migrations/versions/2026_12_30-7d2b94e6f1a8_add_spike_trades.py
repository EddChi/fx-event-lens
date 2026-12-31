"""add spike trades

Revision ID: 7d2b94e6f1a8
Revises: 5e1c7a90b3d4
Create Date: 2026-12-30 01:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7d2b94e6f1a8"
down_revision: str | Sequence[str] | None = "5e1c7a90b3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "spike_check",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("checked_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("normal", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("order_price", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spike_check")),
    )
    op.create_table(
        "spike_trades",
        sa.Column("bought_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("buy_price", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("target", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("sold_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sell_price", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("reached", sa.Boolean(), nullable=True),
        sa.PrimaryKeyConstraint("bought_at", name=op.f("pk_spike_trades")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("spike_trades")
    op.drop_table("spike_check")

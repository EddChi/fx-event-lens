"""add outlook calls

Revision ID: c41f0d6a9e27
Revises: 79c8cd03eca5
Create Date: 2026-12-29 15:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c41f0d6a9e27"
down_revision: str | Sequence[str] | None = "79c8cd03eca5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    def value(name: str) -> sa.Column:
        return sa.Column(name, sa.Numeric(precision=18, scale=6), nullable=False)

    def price(name: str) -> sa.Column:
        return sa.Column(name, sa.Numeric(precision=12, scale=6), nullable=True)

    op.create_table(
        "outlook_calls",
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("view", sa.String(length=8), nullable=False),
        sa.Column("us_month", sa.Date(), nullable=False),
        value("us_inflation"),
        value("us_jobless"),
        value("us_pull"),
        sa.Column("uk_month", sa.Date(), nullable=False),
        value("uk_inflation"),
        value("uk_jobless"),
        value("uk_pull"),
        price("price"),
        price("price_4w"),
        price("price_13w"),
        sa.PrimaryKeyConstraint("week", name=op.f("pk_outlook_calls")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("outlook_calls")
